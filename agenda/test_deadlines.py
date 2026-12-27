from datetime import date
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ai_assistant.mcp_tools import related_data, save_event
from clients.models import Client
from matters.models import Matter

from .deadlines import AndalusianCalendar, CalendarError, calculate_deadline
from .models import CalculatedDeadline, Event
from .services import alerts_for_user, simulate_alerts


class DeadlineTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="jurista")
        self.other = get_user_model().objects.create_user(username="otro")
        client = Client.objects.create(full_name="Cliente ficticio", created_by=self.user, updated_by=self.user)
        self.matter = Matter.objects.create(
            reference="PLAZO-1", title="Asunto", client=client, created_by=self.user, updated_by=self.user,
        )
        self.client.force_login(self.user)
        self.extra_holidays = []

    def api(self, path, parameters):
        if path == "get/search_municipality":
            if parameters["province"] == "MÁLAGA":
                return {"result": ["RONDA", "MÁLAGA", "RONDA ", ""]}
            return {"result": ["SEVILLA"]}
        year = int(parameters["year"])
        if year not in (2026, 2027):
            return {"results": []}
        days = [
            (f"{year}-01-01", "LABORAL", "", ""),
            (f"{year}-04-22", "LOCAL", "SEVILLA", "SEVILLA"),
        ]
        days.extend((day, "LABORAL", "", "") for day in self.extra_holidays if day.startswith(str(year)))
        return {"results": [
            {"dateformat": day + "T00:00:00Z", "type": kind, "province": province,
             "municipality": municipality, "description": day}
            for day, kind, province, municipality in days
        ]}

    def payload(self):
        return {
            "title": "Plazo ficticio", "matter": self.matter.pk, "assignee": self.user.pk,
            "notification_date": "2026-04-20", "working_days": 2, "province": "SEVILLA",
            "municipality": "Sevilla", "status": Event.Status.PENDING,
            "description": "", "scope_confirmed": "on",
        }

    def submit_preview(self, url, payload):
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 200)
        self.assertIn("preview", response.context)
        token = response.context["preview"]["token"]
        return self.client.post(url, {**payload, "confirmation": token})

    @patch("agenda.deadlines.fetch_json")
    def test_civil_computation_skips_holidays_august_and_christmas(self, fetch):
        fetch.side_effect = self.api
        calendar = AndalusianCalendar()
        def result(start, length):
            return calculate_deadline(start, length, "SEVILLA", "SEVILLA", calendar)[0]
        self.assertEqual(result(date(2026, 4, 20), 2), date(2026, 4, 23))
        self.assertEqual(result(date(2026, 7, 30), 2), date(2026, 9, 1))
        self.assertEqual(result(date(2026, 12, 23), 2), date(2027, 1, 8))
        self.assertEqual(result(date(2026, 4, 24), 1), date(2026, 4, 27))

    @patch("agenda.deadlines.fetch_json")
    def test_api_must_cover_the_municipality_and_every_year(self, fetch):
        fetch.side_effect = self.api
        with self.assertRaisesMessage(CalendarError, "municipio"):
            calculate_deadline(date(2026, 4, 20), 2, "SEVILLA", "NOEXISTE", AndalusianCalendar())
        with self.assertRaisesMessage(CalendarError, "Faltan festivos"):
            calculate_deadline(date(2027, 12, 23), 1, "SEVILLA", "SEVILLA", AndalusianCalendar())
        response = self.client.post(reverse("agenda:calculated_create"), {**self.payload(), "municipality": "NOEXISTE"})
        self.assertIn("municipality", response.context["form"].errors)
        self.assertFalse(Event.objects.exists())

    @patch("agenda.deadlines.fetch_json")
    def test_municipalities_endpoint_validates_province_and_surfaces_api_failure(self, fetch):
        fetch.side_effect = self.api
        url = reverse("agenda:deadline_municipalities")
        response = self.client.get(url, {"province": "MÁLAGA"})
        self.assertEqual(response.json(), {"municipalities": ["MÁLAGA", "RONDA"]})
        self.assertEqual(self.client.get(url, {"province": "MADRID"}).status_code, 400)
        fetch.side_effect = CalendarError("API no disponible")
        response = self.client.get(url, {"province": "SEVILLA"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "API no disponible")
        response = self.client.post(reverse("agenda:calculated_create"), self.payload())
        self.assertContains(response, "API no disponible")
        self.assertFalse(Event.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(url, {"province": "SEVILLA"}).status_code, 302)

    @patch("agenda.deadlines.fetch_json")
    def test_municipality_options_follow_province_without_javascript(self, fetch):
        fetch.side_effect = self.api
        url = reverse("agenda:calculated_create")
        response = self.client.post(url, {
            **self.payload(), "province": "MÁLAGA", "load_municipalities": "1",
        })
        self.assertFalse(response.context["form"].is_bound)
        choices = dict(response.context["form"].fields["municipality"].choices)
        self.assertIn("RONDA", choices)
        self.assertNotIn("SEVILLA", choices)
        self.assertContains(response, 'value="Plazo ficticio"')
        self.assertFalse(Event.objects.exists())
        response = self.client.post(url, {**self.payload(), "province": "MÁLAGA"})
        self.assertIn("municipality", response.context["form"].errors)
        self.assertFalse(Event.objects.exists())

    @patch("agenda.deadlines.fetch_json")
    def test_edit_and_preview_preserve_selected_municipality(self, fetch):
        fetch.side_effect = self.api
        url = reverse("agenda:calculated_create")
        response = self.client.post(url, self.payload())
        self.assertContains(response, 'value="SEVILLA" selected')
        self.submit_preview(url, self.payload())
        event = Event.objects.get()
        response = self.client.get(reverse("agenda:calculated_edit", args=[event.pk]))
        self.assertContains(response, 'value="SEVILLA" selected')

    @patch("agenda.deadlines.fetch_json")
    def test_api_rejects_malformed_or_other_municipality_holidays(self, fetch):
        fetch.side_effect = [
            {"result": ["SEVILLA"]},
            {"results": [{"type": "LOCAL", "dateformat": "2026-04-22", "province": "SEVILLA", "municipality": "UTRERA"}]},
        ]
        with self.assertRaisesMessage(CalendarError, "otro municipio"):
            calculate_deadline(date(2026, 4, 20), 2, "SEVILLA", "SEVILLA", AndalusianCalendar())
        fetch.side_effect = [
            {"result": ["SEVILLA"]},
            {"results": [{"type": "LABORAL", "dateformat": "fecha incorrecta"}]},
        ]
        with self.assertRaisesMessage(CalendarError, "fecha de festivo no válida"):
            calculate_deadline(date(2026, 4, 20), 2, "SEVILLA", "SEVILLA", AndalusianCalendar())

    @patch("agenda.deadlines.fetch_json")
    def test_create_refresh_review_and_api_failure_across_views(self, fetch):
        fetch.side_effect = self.api
        response = self.submit_preview(reverse("agenda:calculated_create"), self.payload())
        deadline = CalculatedDeadline.objects.get()
        event = deadline.event
        self.assertRedirects(response, reverse("agenda:event_detail", args=[event.pk]))
        self.assertEqual(timezone.localtime(event.starts_at).date(), date(2026, 4, 23))
        self.assertFalse(deadline.needs_review)

        self.extra_holidays = ["2026-04-21"]
        response = self.client.get(reverse("agenda:calendar"), {"view": "day", "date": "2026-04-24"})
        self.assertContains(response, "Plazo ficticio")
        self.assertContains(response, "El calendario ha cambiado")
        deadline.refresh_from_db()
        event.refresh_from_db()
        self.assertTrue(deadline.needs_review)
        self.assertEqual(timezone.localtime(event.starts_at).date(), date(2026, 4, 24))
        self.assertContains(self.client.get(reverse("dashboard")), "El calendario ha cambiado")
        self.assertContains(self.client.get(reverse("matters:detail", args=[self.matter.pk])), "Revisar cambio")
        old_fingerprint = deadline.calendar_fingerprint
        self.extra_holidays.append("2026-04-23")
        self.client.post(reverse("agenda:calculated_review", args=[event.pk]), {"fingerprint": old_fingerprint})
        deadline.refresh_from_db()
        self.assertTrue(deadline.needs_review)
        self.extra_holidays.remove("2026-04-23")
        self.client.get(reverse("agenda:event_detail", args=[event.pk]))
        deadline.refresh_from_db()
        response = self.client.post(reverse("agenda:calculated_review", args=[event.pk]), {"fingerprint": deadline.calendar_fingerprint})
        self.assertRedirects(response, reverse("agenda:event_detail", args=[event.pk]))
        deadline.refresh_from_db()
        self.assertFalse(deadline.needs_review)

        fetch.side_effect = CalendarError("API no disponible")
        response = self.client.get(reverse("agenda:calendar"), {"view": "day", "date": "2026-04-24"})
        self.assertContains(response, "API no disponible")
        self.assertNotContains(response, "Plazo civil orientativo · Plazo ficticio")
        self.assertContains(self.client.get(reverse("dashboard")), "API no disponible")
        self.assertContains(self.client.get(reverse("matters:detail", args=[self.matter.pk])), "Fecha no disponible")
        self.assertContains(self.client.get(reverse("agenda:event_detail", args=[event.pk])), "No disponible")
        self.assertNotIn(event, alerts_for_user(self.user, date(2026, 4, 24))[1])
        self.assertEqual(simulate_alerts(self.user, date(2026, 4, 24)), 0)
        self.client.post(reverse("agenda:calculated_review", args=[event.pk]))
        deadline.refresh_from_db()
        self.assertEqual(deadline.last_error, "API no disponible")

        fetch.side_effect = self.api
        self.assertContains(self.client.get(reverse("agenda:event_detail", args=[event.pk])), "24/04/2026")
        deadline.refresh_from_db()
        self.assertEqual(deadline.last_error, "")

    @patch("agenda.deadlines.fetch_json")
    def test_edit_scope_access_and_assistant_cannot_modify_calculated_deadline(self, fetch):
        fetch.side_effect = self.api
        invalid = {**self.payload(), "scope_confirmed": ""}
        self.client.post(reverse("agenda:calculated_create"), invalid)
        self.assertFalse(Event.objects.exists())
        self.submit_preview(reverse("agenda:calculated_create"), self.payload())
        event = Event.objects.get()
        self.assertEqual(self.client.get(reverse("agenda:event_edit", args=[event.pk])).status_code, 302)
        self.assertNotIn(event.pk, [item["id"] for item in related_data(self.user.pk, self.matter.pk)["events"]])
        result = save_event(self.user.pk, self.matter.pk, uuid4(), event.pk, {"title": "Cambiar"})
        self.assertIn("error", result)
        event.refresh_from_db()
        self.assertEqual(event.title, "Plazo ficticio")

        response = self.submit_preview(reverse("agenda:calculated_edit", args=[event.pk]), {
            **self.payload(), "working_days": 3,
        })
        self.assertRedirects(response, reverse("agenda:event_detail", args=[event.pk]))
        event.refresh_from_db()
        self.assertEqual(timezone.localtime(event.starts_at).date(), date(2026, 4, 24))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("agenda:calculated_edit", args=[event.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("agenda:calculated_review", args=[event.pk])).status_code, 404)

    @patch("agenda.deadlines.fetch_json")
    def test_preview_requires_confirmation_of_unchanged_data_and_calendar(self, fetch):
        fetch.side_effect = self.api
        url = reverse("agenda:calculated_create")
        payload = self.payload()
        response = self.client.post(url, payload)
        self.assertContains(response, "23/04/2026")
        self.assertContains(response, "22/04/2026")
        self.assertFalse(Event.objects.exists())
        token = response.context["preview"]["token"]
        self.extra_holidays = ["2026-04-21"]
        response = self.client.post(url, {**payload, "confirmation": token})
        self.assertContains(response, "han cambiado")
        self.assertContains(response, "24/04/2026")
        self.assertFalse(Event.objects.exists())
        token = response.context["preview"]["token"]
        response = self.client.post(url, {**payload, "title": "Otro título", "confirmation": token})
        self.assertContains(response, "han cambiado")
        self.assertFalse(Event.objects.exists())
