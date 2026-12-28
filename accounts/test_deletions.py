from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.test import Client as HttpClient, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import DeletedUser
from agenda.models import CalculatedDeadline, Event, SimulatedNotice, Task
from budgets.models import Budget, BudgetLine
from clients.models import Client
from correspondence.models import EmailRecord
from documents.models import Document
from matters.models import Matter
from portal.models import PortalAccount


class LogicalDeletionTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.admin = users.objects.create_user(username="admin", password="password", is_staff=True)
        self.other_admin = users.objects.create_user(username="other-admin", is_staff=True)
        self.employee = users.objects.create_user(username="employee", password="password")
        self.portal_user = users.objects.create_user(username="portal", password="password")
        self.client_record = Client.objects.create(full_name="Cliente", created_by=self.employee, updated_by=self.employee)
        self.portal = PortalAccount.objects.create(user=self.portal_user, client=self.client_record, email="portal@example.test")
        self.matter = Matter.objects.create(reference="EXP-1", title="Expediente", client=self.client_record,
                                            created_by=self.employee, updated_by=self.employee)
        self.document = Document.objects.create(client=self.client_record, matter=self.matter, title="Documento",
                                                original_filename="doc.pdf", file="documents/doc.pdf", uploaded_by=self.employee)
        self.task = Task.objects.create(title="Tarea", matter=self.matter, assignee=self.employee,
                                        due_date=timezone.localdate(), created_by=self.employee, updated_by=self.employee)
        self.event = Event.objects.create(title="Evento", kind=Event.Kind.DEADLINE, matter=self.matter,
                                          assignee=self.employee, starts_at=timezone.now(), created_by=self.employee, updated_by=self.employee)
        self.deadline = CalculatedDeadline.objects.create(
            event=self.event, notification_date=timezone.localdate(), working_days=2,
            province="MÁLAGA", municipality="MÁLAGA", calendar_fingerprint="fingerprint",
            checked_at=timezone.now(),
        )
        self.notice = SimulatedNotice.objects.create(user=self.employee, task=self.task, local_date=timezone.localdate())
        self.budget = Budget.objects.create(client=self.client_record, matter=self.matter,
                                            created_by=self.employee, updated_by=self.employee)
        self.line = BudgetLine.objects.create(budget=self.budget, description="Concepto", quantity=1, unit_price=10)
        self.email = EmailRecord.objects.create(direction=EmailRecord.Direction.INBOUND, provider_id="test-id",
                                               sender="a@example.test", recipient="b@example.test", subject="Correo",
                                               body="Texto", client=self.client_record, matter=self.matter)
        self.client.force_login(self.admin)

    def preview(self, kind, obj):
        return self.client.get(reverse("delete_preview", args=[kind, obj.pk]))

    def confirm(self, kind, obj, preview, **data):
        return self.client.post(reverse("delete_preview", args=[kind, obj.pk]), {
            "confirmation": preview.context["confirmation"], **data,
        })

    def test_client_preview_and_cascade_preserve_data_and_disable_portal(self):
        portal_client = HttpClient()
        portal_client.force_login(self.portal_user)
        preview = self.preview("client", self.client_record)
        for text in ("Cliente", "Expediente", "Documento", "Tarea", "Evento", "Concepto", "Correo", "portal@example.test"):
            self.assertContains(preview, text)
        self.assertEqual(self.confirm("client", self.client_record, preview).status_code, 302)
        for model, obj in ((Client, self.client_record), (Matter, self.matter), (Document, self.document),
                           (Task, self.task), (Event, self.event), (Budget, self.budget), (EmailRecord, self.email)):
            self.assertFalse(model.objects.filter(pk=obj.pk).exists())
            stored = model.all_objects.get(pk=obj.pk)
            self.assertEqual(stored.deleted_by, self.admin)
        self.assertTrue(BudgetLine.objects.filter(pk=self.line.pk).exists())
        self.assertTrue(CalculatedDeadline.objects.filter(pk=self.deadline.pk).exists())
        self.assertTrue(SimulatedNotice.objects.filter(pk=self.notice.pk).exists())
        self.assertEqual(Client.all_objects.get(pk=self.client_record.pk).created_by, self.employee)
        self.assertEqual(Document.all_objects.get(pk=self.document.pk).file.name, "documents/doc.pdf")
        self.portal_user.refresh_from_db()
        self.assertFalse(self.portal_user.is_active)
        self.assertFalse(self.portal_user.has_usable_password())
        self.assertTrue(DeletedUser.objects.filter(user=self.portal_user).exists())
        self.assertNotEqual(portal_client.get(reverse("portal:home")).status_code, 200)
        self.assertEqual(self.client.post(reverse("portal:toggle_access", args=[self.client_record.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("documents:download", args=[self.document.pk])).status_code, 404)

    def test_matter_cascade_does_not_remove_client_or_portal(self):
        preview = self.preview("matter", self.matter)
        self.assertContains(preview, "Documento")
        self.assertEqual(self.confirm("matter", self.matter, preview).status_code, 302)
        self.assertTrue(Client.objects.filter(pk=self.client_record.pk).exists())
        self.portal_user.refresh_from_db()
        self.assertTrue(self.portal_user.is_active)
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())
        self.assertFalse(Budget.objects.filter(pk=self.budget.pk).exists())
        self.assertFalse(EmailRecord.objects.filter(pk=self.email.pk).exists())

    def test_employee_reassignment_preserves_authorship_and_blocks_login(self):
        preview = self.preview("user", self.employee)
        self.assertContains(preview, "Tarea")
        self.assertContains(preview, "Evento")
        response = self.confirm("user", self.employee, preview)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.employee.is_active)
        response = self.confirm("user", self.employee, preview, assignee=self.admin.pk)
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        self.task.refresh_from_db()
        self.event.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertEqual(self.task.assignee, self.admin)
        self.assertEqual(self.event.assignee, self.admin)
        self.assertEqual(self.task.created_by, self.employee)
        self.assertEqual(self.task.updated_by, self.employee)
        self.assertIsNone(authenticate(username="employee", password="password"))
        self.assertEqual(self.client.get(reverse("accounts:user_edit", args=[self.employee.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("accounts:user_list")), "employee")

    def test_permissions_and_admin_protection(self):
        for target in (self.admin, self.other_admin):
            self.assertEqual(self.preview("user", target).status_code, 403)
            self.assertEqual(self.client.post(reverse("delete_preview", args=["user", target.pk])).status_code, 403)
        self.client.force_login(self.employee)
        self.assertEqual(self.preview("client", self.client_record).status_code, 403)
        self.assertEqual(self.client.post(reverse("delete_preview", args=["client", self.client_record.pk])).status_code, 403)

    def test_django_admin_cannot_delete_users_or_reactivate_deleted_ones(self):
        root = get_user_model().objects.create_superuser(username="root", password="password")
        self.client.force_login(root)
        url = reverse("admin:auth_user_delete", args=[self.other_admin.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.client.force_login(self.admin)
        preview = self.preview("user", self.employee)
        self.confirm("user", self.employee, preview, assignee=self.admin.pk)
        self.client.force_login(root)
        self.assertEqual(self.client.get(reverse("admin:auth_user_change", args=[self.employee.pk])).status_code, 302)
        self.employee.refresh_from_db()
        self.employee.is_active = True
        self.employee.set_password("password")
        self.employee.save(update_fields=["is_active", "password"])
        self.assertIsNone(authenticate(username="employee", password="password"))

    def test_deleted_inbound_email_is_not_reimported_by_webhook(self):
        self.email.provider_id = "00000000-0000-0000-0000-000000000001"
        self.email.save()
        preview = self.preview("email", self.email)
        self.confirm("email", self.email, preview)
        event = {"type": "email.received", "data": {"email_id": self.email.provider_id}}
        with self.settings(RESEND_WEBHOOK_SECRET="test"):
            with patch("correspondence.views.Webhook") as webhook, patch("correspondence.views.retrieve_inbound") as retrieve:
                webhook.return_value.verify.return_value = event
                response = self.client.post(reverse("correspondence:webhook"), "{}", content_type="application/json")
        self.assertEqual(response.status_code, 200)
        retrieve.assert_not_called()
        self.assertEqual(EmailRecord.all_objects.filter(provider_id=self.email.provider_id).count(), 1)

    def test_changed_cascade_requires_fresh_confirmation(self):
        preview = self.preview("matter", self.matter)
        Task.objects.create(title="Nueva tarea", matter=self.matter, assignee=self.employee,
                            due_date=timezone.localdate() + timedelta(days=1), created_by=self.admin, updated_by=self.admin)
        response = self.confirm("matter", self.matter, preview)
        self.assertContains(response, "han cambiado")
        self.assertContains(response, "Nueva tarea")
        self.assertTrue(Matter.objects.filter(pk=self.matter.pk).exists())
        self.assertEqual(self.confirm("matter", self.matter, response).status_code, 302)

    def test_each_individual_type_can_be_deleted_without_deleting_its_parent(self):
        for kind, obj in (("document", self.document), ("task", self.task), ("event", self.event),
                          ("budget", self.budget), ("email", self.email)):
            with self.subTest(kind=kind):
                preview = self.preview(kind, obj)
                self.assertEqual(self.confirm(kind, obj, preview).status_code, 302)
                self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())
                self.assertTrue(Matter.objects.filter(pk=self.matter.pk).exists())

    def test_deleted_parent_hides_late_related_records(self):
        Client.all_objects.filter(pk=self.client_record.pk).update(deleted_at=timezone.now(), deleted_by=self.admin)
        for model, obj in ((Matter, self.matter), (Document, self.document), (Task, self.task),
                           (Event, self.event), (Budget, self.budget), (EmailRecord, self.email)):
            self.assertFalse(model.objects.filter(pk=obj.pk).exists())

    def test_stale_instance_cannot_restore_a_deleted_record(self):
        preview = self.preview("document", self.document)
        self.assertEqual(self.confirm("document", self.document, preview).status_code, 302)
        self.document.title = "Edición anterior al borrado"
        with self.assertRaises(ValidationError):
            self.document.save()
        self.assertFalse(Document.objects.filter(pk=self.document.pk).exists())

    def test_confirmation_requires_csrf(self):
        client = HttpClient(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(reverse("delete_preview", args=["client", self.client_record.pk])).status_code, 403)
