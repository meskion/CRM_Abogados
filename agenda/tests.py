from datetime import date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import Client as HttpClient, TestCase
from django.urls import reverse
from django.utils import timezone

from matters.models import Matter
from portal.models import PORTAL_GROUP, PortalAccount

from .forms import EventForm, TaskForm
from .models import Event, SimulatedNotice, Task
from .services import alerts_for_user, simulate_alerts


class AgendaTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="abogada", password="test-pass-123")
        self.other = users.objects.create_user(username="compañero", password="test-pass-123")
        from clients.models import Client

        client = Client.objects.create(full_name="Cliente ficticio", created_by=self.user, updated_by=self.user)
        self.matter = Matter.objects.create(reference="DEMO-1", title="Asunto ficticio", client=client, created_by=self.user, updated_by=self.user)
        self.client.force_login(self.user)
        self.today = date(2026, 12, 23)

    def task(self, title, offset, user=None, status=Task.Status.PENDING):
        return Task.objects.create(
            title=title, matter=self.matter, assignee=user or self.user,
            due_date=self.today + timedelta(days=offset), status=status,
            created_by=self.user, updated_by=self.user,
        )

    def event(self, title, offset, kind=Event.Kind.DEADLINE, user=None, status=Event.Status.PENDING):
        local_time = datetime.combine(self.today + timedelta(days=offset), datetime.min.time()).replace(hour=12, tzinfo=ZoneInfo("Europe/Madrid"))
        return Event.objects.create(
            title=title, kind=kind, matter=self.matter, assignee=user or self.user,
            starts_at=local_time, status=status, created_by=self.user, updated_by=self.user,
        )

    def test_create_and_update_assigned_task(self):
        response = self.client.post(reverse("agenda:task_create"), {
            "title": "Preparar escrito", "matter": self.matter.pk, "assignee": self.user.pk,
            "due_date": "2026-12-30", "status": Task.Status.PENDING, "priority": Task.Priority.HIGH, "description": "",
        })
        self.assertRedirects(response, reverse("agenda:tasks"))
        task = Task.objects.get(title="Preparar escrito")
        self.assertEqual(task.created_by, self.user)
        self.assertEqual(task.priority, Task.Priority.HIGH)
        response = self.client.post(reverse("agenda:task_edit", args=[task.pk]), {
            "title": task.title, "matter": self.matter.pk, "assignee": self.user.pk,
            "due_date": "2026-12-30", "status": Task.Status.COMPLETED, "priority": Task.Priority.URGENT, "description": "",
        })
        self.assertRedirects(response, reverse("agenda:tasks"))
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.COMPLETED)
        self.assertEqual(task.priority, Task.Priority.URGENT)

    def test_share_appointment_requires_matter_and_only_applies_when_explicit(self):
        data = {
            "title": "Cita compartida", "kind": Event.Kind.APPOINTMENT, "matter": self.matter.pk,
            "assignee": self.user.pk, "starts_at": "2027-01-15T10:30", "status": Event.Status.PENDING,
            "description": "Información interna",
        }
        response = self.client.post(reverse("agenda:event_create"), data)
        self.assertRedirects(response, reverse("agenda:calendar"))
        event = Event.objects.get(title=data["title"])
        self.assertFalse(event.visible_to_client)
        response = self.client.post(reverse("agenda:event_edit", args=[event.pk]), {**data, "visible_to_client": "on"})
        self.assertRedirects(response, reverse("agenda:calendar"))
        event.refresh_from_db()
        self.assertTrue(event.visible_to_client)
        for invalid in ({**data, "matter": "", "visible_to_client": "on"},
                        {**data, "kind": Event.Kind.DEADLINE, "visible_to_client": "on"}):
            response = self.client.post(reverse("agenda:event_edit", args=[event.pk]), invalid)
            self.assertFormError(response.context["form"], "visible_to_client", "Solo se pueden compartir citas vinculadas a un expediente.")
        event.refresh_from_db()
        self.assertTrue(event.visible_to_client)
        self.client.post(reverse("agenda:event_edit", args=[event.pk]), data)
        event.refresh_from_db()
        self.assertFalse(event.visible_to_client)

    def test_assignees_exclude_portal_accounts_and_group_members(self):
        users = get_user_model()
        portal_user = users.objects.create_user(username="cliente")
        PortalAccount.objects.create(user=portal_user, client=self.matter.client, email="cliente@example.test")
        group_user = users.objects.create_user(username="grupo_portal")
        group_user.groups.add(Group.objects.create(name=PORTAL_GROUP))
        inactive_user = users.objects.create_user(username="inactivo", is_active=False)
        admin = users.objects.create_user(username="admin", is_staff=True)
        for form_class in (TaskForm, EventForm):
            choices = form_class().fields["assignee"].queryset
            self.assertEqual(set(choices), {self.user, self.other, admin})
            self.assertNotIn(portal_user, choices)
            self.assertNotIn(group_user, choices)
            self.assertNotIn(inactive_user, choices)

        payloads = [
            ("agenda:task_create", {"title": "Tarea", "matter": self.matter.pk,
                                    "due_date": "2026-12-30", "status": Task.Status.PENDING,
                                    "priority": Task.Priority.MEDIUM}),
            ("agenda:event_create", {"title": "Cita", "matter": self.matter.pk,
                                     "kind": Event.Kind.APPOINTMENT, "starts_at": "2026-12-30T12:00",
                                     "status": Event.Status.PENDING}),
        ]
        for url, data in payloads:
            for user in (portal_user, group_user):
                response = self.client.post(reverse(url), {**data, "assignee": user.pk})
                self.assertEqual(response.status_code, 200)
                self.assertIn("assignee", response.context["form"].errors)
        self.assertFalse(Task.objects.exists())
        self.assertFalse(Event.objects.exists())

    def test_unassigned_user_can_view_tasks_but_not_modify_them_or_access_events(self):
        task = self.task("Tarea ajena", 0, self.other)
        event = self.event("Cita ajena", 0, Event.Kind.APPOINTMENT, self.other)
        response = self.client.get(reverse("agenda:task_detail", args=[task.pk]))
        self.assertContains(response, task.title)
        self.assertNotContains(response, reverse("agenda:task_edit", args=[task.pk]))
        self.assertEqual(self.client.get(reverse("agenda:event_detail", args=[event.pk])).status_code, 404)
        for url in [
            reverse("agenda:task_edit", args=[task.pk]),
            reverse("agenda:event_edit", args=[event.pk]),
        ]:
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, {}).status_code, 404)
        self.assertNotContains(self.client.get(reverse("agenda:tasks")), task.title)
        self.assertNotContains(self.client.get(reverse("agenda:calendar"), {"date": self.today.isoformat()}), event.title)
        self.assertNotContains(self.client.get(reverse("dashboard")), task.title)
        self.assertNotContains(self.client.get(reverse("dashboard")), event.title)

    def test_kanban_scopes_filters_and_priority_order(self):
        urgent_later = self.task("Urgente posterior", 2)
        urgent_later.priority = Task.Priority.URGENT
        urgent_later.save()
        urgent_earlier = self.task("Urgente anterior", 1)
        urgent_earlier.priority = Task.Priority.URGENT
        urgent_earlier.save()
        high = self.task("Alta", 0)
        high.priority = Task.Priority.HIGH
        high.save()
        low = self.task("Baja", 0)
        low.priority = Task.Priority.LOW
        low.save()
        underway = self.task("Trabajo iniciado", 0, status=Task.Status.IN_PROGRESS)
        completed = self.task("Trabajo terminado", 0, status=Task.Status.COMPLETED)
        other = self.task("Tarea de compañera", 0, self.other)
        response = self.client.get(reverse("agenda:tasks"))
        columns = response.context["columns"]
        self.assertEqual([column["value"] for column in columns], list(Task.Status.values))
        self.assertEqual(columns[0]["tasks"], [urgent_earlier, urgent_later, high, low])
        self.assertEqual(columns[1]["tasks"], [underway])
        self.assertEqual(columns[2]["tasks"], [completed])
        self.assertContains(response, "Urgente")
        self.assertContains(response, "23/12/2026")
        self.assertContains(response, self.user.username)
        self.assertNotContains(response, other.title)

        response = self.client.get(reverse("agenda:tasks"), {"scope": "office", "status": Task.Status.PENDING})
        self.assertContains(response, other.title)
        self.assertContains(response, self.other.username)
        self.assertEqual(len(response.context["columns"]), 1)
        self.assertEqual(response.context["columns"][0]["tasks"], [urgent_earlier, urgent_later, high, other, low])
        self.assertContains(response, reverse("agenda:task_detail", args=[other.pk]))
        self.assertNotContains(response, reverse("agenda:task_status", args=[other.pk]))
        self.assertNotContains(response, underway.title)
        self.assertNotContains(response, completed.title)
        self.assertContains(response, 'scope=mine&amp;status=pending')
        response = self.client.get(reverse("agenda:task_detail", args=[other.pk]), {"scope": "office", "status": "pending"})
        self.assertContains(response, '?scope=office&amp;status=pending')
        for invalid in [{"scope": "unknown"}, {"status": "unknown"}]:
            self.assertEqual(self.client.get(reverse("agenda:tasks"), invalid).status_code, 404)

    def test_change_task_status_requires_owner_post_csrf_and_valid_choices(self):
        task = self.task("Tarea propia", 0)
        other_task = self.task("Tarea ajena", 0, self.other)
        url = reverse("agenda:task_status", args=[task.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = HttpClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url, {"status": Task.Status.IN_PROGRESS}).status_code, 403)
        self.assertEqual(self.client.post(reverse("agenda:task_status", args=[other_task.pk]), {"status": Task.Status.COMPLETED}).status_code, 404)
        self.assertEqual(self.client.post(url, {"status": "invalid"}).status_code, 404)
        self.assertEqual(self.client.post(url, {"status": Task.Status.COMPLETED, "scope": "invalid"}).status_code, 404)
        response = self.client.post(url, {
            "status": Task.Status.IN_PROGRESS, "scope": "office", "status_filter": Task.Status.PENDING,
        })
        self.assertRedirects(response, reverse("agenda:tasks") + "?scope=office&status=pending")
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.IN_PROGRESS)
        self.assertEqual(task.updated_by, self.user)
        self.client.logout()
        self.assertEqual(self.client.post(url, {"status": Task.Status.COMPLETED}).status_code, 302)

    def test_in_progress_tasks_have_personal_alerts_and_simulation(self):
        task = self.task("Trabajo en curso", 0, status=Task.Status.IN_PROGRESS)
        self.task("En curso ajena", 0, self.other, status=Task.Status.IN_PROGRESS)
        self.task("Terminada", 0, status=Task.Status.COMPLETED)
        tasks, _ = alerts_for_user(self.user, self.today)
        self.assertEqual(list(tasks), [task])
        self.assertEqual(simulate_alerts(self.user, self.today), 1)
        self.assertEqual(simulate_alerts(self.user, self.today), 0)

    def test_task_priority_defaults_to_medium_and_is_editable(self):
        task = self.task("Tarea existente", 0)
        self.assertEqual(task.priority, Task.Priority.MEDIUM)
        response = self.client.get(reverse("agenda:task_edit", args=[task.pk]))
        self.assertEqual(response.context["form"]["priority"].value(), Task.Priority.MEDIUM)
        self.assertContains(self.client.get(reverse("agenda:task_detail", args=[task.pk])), "Media")

    def test_anonymous_cannot_access_agenda_or_simulate(self):
        self.client.logout()
        for method, url in [
            ("get", reverse("agenda:calendar")),
            ("get", reverse("agenda:tasks")),
            ("get", reverse("agenda:task_detail", args=[1])),
            ("get", reverse("agenda:event_detail", args=[1])),
            ("post", reverse("agenda:simulate")),
        ]:
            self.assertEqual(getattr(self.client, method)(url).status_code, 302)

    def test_matter_shows_only_own_items_associated_with_it(self):
        task = self.task("Tarea propia", 0)
        event = self.event("Cita propia", 1, Event.Kind.APPOINTMENT)
        self.task("Tarea ajena", 0, self.other)
        self.event("Cita ajena", 0, Event.Kind.APPOINTMENT, self.other)
        other_matter = Matter.objects.create(
            reference="DEMO-2", title="Otro asunto", client=self.matter.client,
            created_by=self.user, updated_by=self.user,
        )
        other_task = self.task("Tarea de otro asunto", 0)
        other_task.matter = other_matter
        other_task.save()
        other_event = self.event("Cita sin asunto", 0, Event.Kind.APPOINTMENT)
        other_event.matter = None
        other_event.save()
        response = self.client.get(reverse("matters:detail", args=[self.matter.pk]))
        for title in [task.title, event.title]:
            self.assertContains(response, title)
        for title in ["Tarea ajena", "Cita ajena", other_task.title, other_event.title]:
            self.assertNotContains(response, title)
        self.assertContains(response, reverse("agenda:task_detail", args=[task.pk]))
        self.assertContains(response, reverse("agenda:event_detail", args=[event.pk]))
        response = self.client.get(reverse("matters:detail", args=[other_matter.pk]))
        self.assertContains(response, other_task.title)
        self.assertNotContains(response, event.title)

    def test_matter_shows_empty_agenda_message(self):
        response = self.client.get(reverse("matters:detail", args=[self.matter.pk]))
        self.assertContains(response, "No tienes tareas ni eventos asignados a este expediente.")

    def test_detail_pages_show_fields_without_editable_form(self):
        task = self.task("Revisar expediente", 1, status=Task.Status.COMPLETED)
        task.description = "Notas de la tarea"
        task.save()
        event = self.event("Reunión ficticia", 1, Event.Kind.APPOINTMENT)
        event.ends_at = event.starts_at + timedelta(hours=1)
        event.description = "Notas de la reunión"
        event.save()
        for item, name, values in [
            (task, "task", ["Revisar expediente", "Notas de la tarea", "24/12/2026", "Completada"]),
            (event, "event", ["Reunión ficticia", "Notas de la reunión", "24/12/2026 12:00", "24/12/2026 13:00", "Cita"]),
        ]:
            response = self.client.get(reverse(f"agenda:{name}_detail", args=[item.pk]))
            for value in values + [self.matter.reference, self.user.username]:
                self.assertContains(response, value)
            self.assertContains(response, reverse(f"agenda:{name}_edit", args=[item.pk]))
            self.assertNotContains(response, 'name="title"')

        event.matter = None
        event.ends_at = None
        event.save()
        response = self.client.get(reverse("agenda:event_detail", args=[event.pk]))
        self.assertContains(response, "Sin expediente")

    def test_edit_forms_preserve_existing_matter_and_event_kind(self):
        task = self.task("Tarea", 0)
        event = self.event("Vencimiento", 0, Event.Kind.DEADLINE)
        task_form = self.client.get(reverse("agenda:task_edit", args=[task.pk])).context["form"]
        event_form = self.client.get(reverse("agenda:event_edit", args=[event.pk])).context["form"]
        self.assertEqual(task_form["matter"].value(), self.matter.pk)
        self.assertEqual(event_form["matter"].value(), self.matter.pk)
        self.assertEqual(event_form["kind"].value(), Event.Kind.DEADLINE)

    def test_agenda_links_open_details(self):
        self.today = timezone.localdate()
        task = self.task("Tarea visible", 1)
        event = self.event("Cita visible", 1, Event.Kind.APPOINTMENT)
        task_url = reverse("agenda:task_detail", args=[task.pk])
        event_url = reverse("agenda:event_detail", args=[event.pk])
        for response in [
            self.client.get(reverse("agenda:calendar"), {"view": "day", "date": task.due_date.isoformat()}),
            self.client.get(reverse("dashboard")),
        ]:
            self.assertContains(response, task_url)
            self.assertContains(response, event_url)
        self.assertContains(self.client.get(reverse("agenda:tasks")), task_url)

    def test_event_form_requires_matter_for_deadline_and_valid_range(self):
        data = {
            "title": "Plazo ficticio", "kind": Event.Kind.DEADLINE, "matter": "",
            "assignee": self.user.pk, "starts_at": "2026-12-23T12:00",
            "ends_at": "", "status": Event.Status.PENDING, "description": "",
        }
        form = EventForm(data)
        self.assertFalse(form.is_valid())
        self.assertIn("matter", form.errors)
        data.update(kind=Event.Kind.APPOINTMENT, ends_at="2026-12-23T11:00")
        form = EventForm(data)
        self.assertFalse(form.is_valid())
        self.assertIn("ends_at", form.errors)

    def test_create_and_cancel_deadline(self):
        data = {
            "title": "Vencimiento de prueba", "kind": Event.Kind.DEADLINE,
            "matter": self.matter.pk, "assignee": self.user.pk,
            "starts_at": "2026-12-30T12:00", "ends_at": "",
            "status": Event.Status.PENDING, "description": "",
        }
        response = self.client.post(reverse("agenda:event_create"), data)
        self.assertRedirects(response, reverse("agenda:calendar"))
        event = Event.objects.get(title=data["title"])
        self.assertEqual(event.matter, self.matter)
        data["status"] = Event.Status.CANCELLED
        response = self.client.post(reverse("agenda:event_edit", args=[event.pk]), data)
        self.assertRedirects(response, reverse("agenda:calendar"))
        event.refresh_from_db()
        self.assertEqual(event.status, Event.Status.CANCELLED)

    def test_event_form_rejects_nonexistent_or_ambiguous_madrid_times(self):
        for value in ["2026-03-29T02:30", "2026-10-25T02:30"]:
            form = EventForm({
                "title": "Cita ficticia", "kind": Event.Kind.APPOINTMENT, "matter": "",
                "assignee": self.user.pk, "starts_at": value, "ends_at": "",
                "status": Event.Status.PENDING, "description": "",
            })
            self.assertFalse(form.is_valid(), value)
            self.assertIn("starts_at", form.errors)

    def test_alert_window_and_personal_scope(self):
        for offset in [-1, 0, 7, 8]:
            self.task(f"Tarea {offset}", offset)
            self.event(f"Plazo {offset}", offset)
            self.event(f"Cita {offset}", offset, Event.Kind.APPOINTMENT)
        self.task("Tarea terminada", 0, status=Task.Status.COMPLETED)
        self.event("Plazo cancelado", 0, status=Event.Status.CANCELLED)
        self.task("Tarea de otro", 0, self.other)
        self.event("Plazo de otro", 0, user=self.other)

        with timezone.override("Europe/Madrid"):
            now = datetime(2026, 12, 23, 9, tzinfo=ZoneInfo("Europe/Madrid"))
            tasks, events = alerts_for_user(self.user, self.today, now)
            self.assertEqual(set(tasks.values_list("title", flat=True)), {"Tarea -1", "Tarea 0", "Tarea 7"})
            self.assertEqual(set(events.values_list("title", flat=True)), {"Plazo -1", "Plazo 0", "Plazo 7", "Cita 0", "Cita 7"})

    def test_appointment_that_passed_today_does_not_trigger_alert(self):
        appointment = self.event("Cita pasada", 0, Event.Kind.APPOINTMENT)
        now = datetime(2026, 12, 23, 13, tzinfo=ZoneInfo("Europe/Madrid"))
        with timezone.override("Europe/Madrid"):
            _, events = alerts_for_user(self.user, self.today, now)
            self.assertNotIn(appointment, events)

    def test_simulation_is_idempotent_per_user_item_and_local_day(self):
        task = self.task("Tarea ficticia", 0)
        self.event("Vencimiento ficticio", 0)
        self.assertEqual(simulate_alerts(self.user, self.today), 2)
        self.assertEqual(simulate_alerts(self.user, self.today), 0)
        self.assertEqual(simulate_alerts(self.user, self.today + timedelta(days=1)), 2)
        task.assignee = self.other
        task.save(update_fields=["assignee"])
        self.assertEqual(simulate_alerts(self.user, self.today + timedelta(days=1)), 0)
        self.assertEqual(simulate_alerts(self.other, self.today), 1)

    def test_notice_uniqueness_is_enforced_by_database(self):
        task = self.task("Tarea ficticia", 0)
        SimulatedNotice.objects.create(user=self.user, task=task, local_date=self.today)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SimulatedNotice.objects.create(user=self.user, task=task, local_date=self.today)

    def test_simulation_requires_post_and_csrf_and_dashboard_get_is_read_only(self):
        self.task("Tarea pendiente", 0)
        with patch("agenda.services.timezone.localdate", return_value=self.today):
            self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
            self.assertFalse(SimulatedNotice.objects.exists())
            self.assertEqual(self.client.get(reverse("agenda:simulate")).status_code, 405)
            response = self.client.post(reverse("agenda:simulate"))
            self.assertContains(response, "simulado")
            self.assertContains(response, "No se ha enviado ningún mensaje real")
            self.assertEqual(SimulatedNotice.objects.count(), 1)
            self.client.post(reverse("agenda:simulate"))
            self.assertEqual(SimulatedNotice.objects.count(), 1)
        csrf_client = HttpClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(reverse("agenda:simulate")).status_code, 403)

    def test_calendar_views_handle_year_boundaries_and_display_only_period(self):
        self.task("Último día", 8)
        self.task("Primer día", 9)
        self.event("Cita primer día", 9, Event.Kind.APPOINTMENT)
        response = self.client.get(reverse("agenda:calendar"), {"view": "day", "date": "2027-01-01"})
        self.assertContains(response, "Primer día")
        self.assertContains(response, "Cita primer día")
        self.assertNotContains(response, "Último día")
        response = self.client.get(reverse("agenda:calendar"), {"view": "week", "date": "2027-01-01"})
        self.assertContains(response, "Último día")
        self.assertContains(response, "Primer día")
        response = self.client.get(reverse("agenda:calendar"), {"view": "month", "date": "2026-12-31"})
        self.assertContains(response, "Último día")
        self.assertNotContains(response, "Primer día")
        self.assertEqual(self.client.get(reverse("agenda:calendar"), {"view": "year"}).status_code, 404)

    def test_madrid_local_date_drives_event_calendar(self):
        event = self.event("Cambio de fecha", 0)
        event.starts_at = datetime(2026, 12, 31, 23, 30, tzinfo=ZoneInfo("UTC"))
        event.save(update_fields=["starts_at"])
        response = self.client.get(reverse("agenda:calendar"), {"view": "day", "date": "2027-01-01"})
        self.assertContains(response, "Cambio de fecha")
        self.assertContains(response, "00:30")
