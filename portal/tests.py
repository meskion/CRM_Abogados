import re
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client as HttpClient, TestCase, override_settings
from django.urls import reverse

from agenda.models import Event
from clients.models import Client
from documents.models import Document
from matters.models import Matter

from .models import PortalAccount


@override_settings(
    DEBUG=True,
    PUBLIC_BASE_URL="http://testserver",
    MAIL_ENABLED=True,
    RESEND_API_KEY="test-key",
    RESEND_FROM_EMAIL="onboarding@resend.dev",
    RESEND_REPLY_TO="",
    MAIL_ALLOWED_RECIPIENTS={"portal@example.test"},
    MAIL_MIN_INTERVAL_SECONDS=0,
)
class PortalTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="employee", password="test-password")
        self.client_record = Client.objects.create(
            full_name="Cliente ficticio", email="portal@example.test",
            created_by=self.staff, updated_by=self.staff,
        )
        self.other_client = Client.objects.create(
            full_name="Otro cliente", email="otro@example.test",
            created_by=self.staff, updated_by=self.staff,
        )
        self.matter = Matter.objects.create(
            reference="OWN-1", title="Asunto propio", description="Nota interna",
            client=self.client_record, created_by=self.staff, updated_by=self.staff,
        )
        self.other_matter = Matter.objects.create(
            reference="OTHER-1", title="Asunto ajeno", client=self.other_client,
            created_by=self.staff, updated_by=self.staff,
        )
        self.client.force_login(self.staff)

    def invitation(self, mocked_send):
        response = self.client.post(reverse("portal:invite", args=[self.client_record.pk]))
        self.assertRedirects(response, reverse("clients:detail", args=[self.client_record.pk]))
        body = mocked_send.call_args.args[0]["text"]
        return urlsplit(re.search(r"https?://\S+", body).group()).path

    def portal_visitor(self):
        user = get_user_model().objects.create_user(username="portal-test", password="test-password")
        PortalAccount.objects.create(user=user, client=self.client_record, email="portal@example.test")
        visitor = HttpClient()
        visitor.force_login(user)
        return visitor

    def test_portal_shares_only_selected_documents_of_own_matter_and_revocation_is_immediate(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=Path(directory)):
            def document(title, client, matter, visible):
                return Document.objects.create(
                    title=title, client=client, matter=matter, visible_to_client=visible,
                    original_filename="ejemplo.txt", file=SimpleUploadedFile("ejemplo.txt", b"texto ficticio"),
                    notes="Nota interna documental", uploaded_by=self.staff,
                )

            visible = document("Documento compartido", self.client_record, self.matter, True)
            private = document("Documento privado", self.client_record, self.matter, False)
            foreign = document("Documento ajeno", self.other_client, self.other_matter, True)
            unattached = document("Sin expediente", self.client_record, None, True)
            mismatch = document("Asociación incorrecta", self.client_record, self.other_matter, True)
            visitor = self.portal_visitor()
            page = visitor.get(reverse("portal:matter", args=[self.matter.pk]))
            self.assertContains(page, visible.title)
            for record in (private, foreign, unattached, mismatch):
                self.assertNotContains(page, record.title)
                self.assertEqual(visitor.get(reverse("portal:document_download", args=[record.pk])).status_code, 404)
            self.assertNotContains(page, "Nota interna documental")
            response = visitor.get(reverse("portal:document_download", args=[visible.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b"texto ficticio")
            response.close()
            visible.visible_to_client = False
            visible.save(update_fields=["visible_to_client"])
            self.assertEqual(visitor.get(reverse("portal:document_download", args=[visible.pk])).status_code, 404)
            self.assertNotContains(visitor.get(reverse("portal:matter", args=[self.matter.pk])), visible.title)
            self.assertRedirects(visitor.get(reverse("documents:download", args=[visible.pk])), reverse("portal:home"))
            self.assertRedirects(visitor.post(reverse("documents:visibility", args=[private.pk]), {"visible_to_client": "1"}), reverse("portal:home"))
            private.refresh_from_db()
            self.assertFalse(private.visible_to_client)
            self.assertEqual(self.client.get(reverse("portal:document_download", args=[visible.pk])).status_code, 403)

    def test_calendar_only_displays_shared_appointments_of_customer_without_internal_descriptions(self):
        def appointment(title, matter, visible, kind=Event.Kind.APPOINTMENT, status=Event.Status.PENDING):
            return Event.objects.create(
                title=title, matter=matter, visible_to_client=visible, kind=kind, status=status,
                starts_at=datetime(2027, 1, 15, 10, 30, tzinfo=ZoneInfo("Europe/Madrid")),
                description="Descripción interna secreta", assignee=self.staff,
                created_by=self.staff, updated_by=self.staff,
            )

        shared = appointment("Cita compartida", self.matter, True)
        cancelled = appointment("Cita cancelada", self.matter, True, status=Event.Status.CANCELLED)
        appointment("Cita privada", self.matter, False)
        appointment("Cita ajena", self.other_matter, True)
        appointment("Vencimiento interno", self.matter, True, kind=Event.Kind.DEADLINE)
        appointment("Cita sin expediente", None, True)
        visitor = self.portal_visitor()
        response = visitor.get(reverse("portal:calendar"))
        for value in (shared.title, cancelled.title, "Cancelado", "15/01/2027", self.matter.reference):
            self.assertContains(response, value)
        for value in ("Cita privada", "Cita ajena", "Vencimiento interno", "Cita sin expediente", "Descripción interna secreta"):
            self.assertNotContains(response, value)
        shared.visible_to_client = False
        shared.save(update_fields=["visible_to_client"])
        self.assertNotContains(visitor.get(reverse("portal:calendar")), shared.title)
        self.assertEqual(self.client.get(reverse("portal:calendar")).status_code, 403)

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_invitation_activation_and_strict_client_isolation(self, mocked_send):
        link = self.invitation(mocked_send)
        account = PortalAccount.objects.get(client=self.client_record)
        self.assertFalse(account.user.has_usable_password())
        visitor = HttpClient()
        response = visitor.get(link)
        self.assertEqual(response.status_code, 302)
        confirm_url = response["Location"]
        response = visitor.post(confirm_url, {
            "new_password1": "Una-clave-segura-123",
            "new_password2": "Una-clave-segura-123",
        })
        self.assertRedirects(response, reverse("portal:password_complete"))
        login = visitor.post(reverse("login") + "?next=/clients/", {
            "username": "portal@example.test", "password": "Una-clave-segura-123",
        })
        self.assertRedirects(login, reverse("portal:home"))
        response = visitor.get(reverse("portal:home"))
        self.assertContains(response, "Asunto propio")
        self.assertNotContains(response, "Asunto ajeno")
        self.assertNotContains(response, "Nota interna")
        self.assertEqual(visitor.get(reverse("portal:matter", args=[self.matter.pk])).status_code, 200)
        for matter_id in [self.other_matter.pk, 999999]:
            self.assertRedirects(visitor.get(reverse("portal:matter", args=[matter_id])), reverse("portal:home"))
        for url in [
            reverse("dashboard"), reverse("clients:list"), reverse("matters:list"),
            reverse("documents:list"), reverse("agenda:tasks"), reverse("budgets:list"),
            reverse("correspondence:list"), reverse("portal:invite", args=[self.other_client.pk]),
        ]:
            with self.subTest(url=url):
                self.assertRedirects(visitor.get(url), reverse("portal:home"))
        self.assertRedirects(visitor.post(reverse("portal:invite", args=[self.other_client.pk])), reverse("portal:home"))
        self.assertFalse(PortalAccount.objects.filter(client=self.other_client).exists())
        self.assertRedirects(visitor.post(reverse("portal:toggle_access", args=[self.client_record.pk])), reverse("portal:home"))
        account.user.refresh_from_db()
        self.assertTrue(account.user.is_active)
        self.assertRedirects(visitor.post(reverse("logout")), reverse("login"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertContains(HttpClient().get(link), "no es válido o ha caducado", status_code=200)

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_password_reset_only_for_portal_accounts(self, mocked_send):
        self.invitation(mocked_send)
        account = PortalAccount.objects.get(client=self.client_record)
        account.user.set_password("Una-clave-segura-123")
        account.user.save(update_fields=["password"])
        mocked_send.reset_mock()
        visitor = HttpClient()
        for email in ["unknown@example.test", self.staff.email]:
            visitor.post(reverse("portal:password_reset"), {"email": email or "other@example.test"})
        mocked_send.assert_not_called()
        response = visitor.post(reverse("portal:password_reset"), {"email": "PORTAL@example.test"})
        self.assertRedirects(response, reverse("portal:password_reset_done"))
        mocked_send.assert_called_once()
        link = urlsplit(re.search(r"https?://\S+", mocked_send.call_args.args[0]["text"]).group()).path
        confirm = visitor.get(link)["Location"]
        self.assertRedirects(visitor.post(confirm, {
            "new_password1": "Otra-clave-segura-456",
            "new_password2": "Otra-clave-segura-456",
        }), reverse("portal:password_complete"))
        self.assertTrue(visitor.login(username="portal@example.test", password="Otra-clave-segura-456"))

    @override_settings(MAIL_ALLOWED_RECIPIENTS=set())
    @patch("correspondence.services.resend.Emails.send")
    def test_invitation_blocks_unapproved_recipient(self, mocked_send):
        response = self.client.post(reverse("portal:invite", args=[self.client_record.pk]), follow=True)
        self.assertContains(response, "no está autorizada")
        mocked_send.assert_not_called()

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_pending_invitation_can_be_resent_after_client_email_changes(self, mocked_send):
        old_link = self.invitation(mocked_send)
        self.client_record.email = "replacement@example.test"
        self.client_record.save(update_fields=["email"])
        with override_settings(MAIL_ALLOWED_RECIPIENTS={"replacement@example.test"}):
            self.client.post(reverse("portal:invite", args=[self.client_record.pk]))
        account = PortalAccount.objects.get(client=self.client_record)
        self.assertEqual(account.email, "replacement@example.test")
        self.assertEqual(account.user.username, "replacement@example.test")
        self.assertEqual(mocked_send.call_args.args[0]["to"], ["replacement@example.test"])
        self.assertContains(HttpClient().get(old_link), "no es válido o ha caducado")

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_pending_account_can_request_a_new_invitation(self, mocked_send):
        self.invitation(mocked_send)
        mocked_send.reset_mock()
        visitor = HttpClient()
        visitor.post(reverse("portal:password_reset"), {"email": "portal@example.test"})
        mocked_send.assert_called_once()
        self.assertIn("Invitación", mocked_send.call_args.args[0]["subject"])

    def test_invitation_requires_csrf(self):
        client = HttpClient(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post(reverse("portal:invite", args=[self.client_record.pk])).status_code, 403)

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_portal_account_cannot_be_edited_as_an_employee(self, mocked_send):
        self.invitation(mocked_send)
        account = PortalAccount.objects.get(client=self.client_record)
        admin = get_user_model().objects.create_user(username="admin", password="test-password", is_staff=True)
        self.client.force_login(admin)
        self.assertNotContains(self.client.get(reverse("accounts:user_list")), account.user.username)
        self.assertEqual(self.client.get(reverse("accounts:user_edit", args=[account.user_id])).status_code, 404)

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_only_admin_can_revoke_access_and_invalidate_old_invitation(self, mocked_send):
        link = self.invitation(mocked_send)
        url = reverse("portal:toggle_access", args=[self.client_record.pk])
        self.assertEqual(self.client.post(url).status_code, 403)
        admin = get_user_model().objects.create_user(username="admin", password="test-password", is_staff=True)
        self.client.force_login(admin)
        self.client.post(url)
        account = PortalAccount.objects.get(client=self.client_record)
        self.assertFalse(account.user.is_active)
        self.client.post(url)
        account.user.refresh_from_db()
        self.assertTrue(account.user.is_active)
        self.assertContains(HttpClient().get(link), "no es válido o ha caducado")

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "test-invitation"})
    def test_removed_portal_profile_does_not_grant_employee_access(self, mocked_send):
        self.invitation(mocked_send)
        account = PortalAccount.objects.get(client=self.client_record)
        user = account.user
        account.delete()
        visitor = HttpClient()
        visitor.force_login(user)
        self.assertEqual(visitor.get(reverse("clients:list")).status_code, 403)
        self.assertEqual(visitor.get(reverse("portal:home")).status_code, 403)
        admin = get_user_model().objects.create_user(username="admin", password="test-password", is_staff=True)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("accounts:user_edit", args=[user.pk])).status_code, 404)
