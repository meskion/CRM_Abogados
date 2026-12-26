import base64
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client as HttpClient, TestCase, override_settings
from django.urls import reverse
from resend.exceptions import ResendError
from svix.webhooks import Webhook

from clients.models import Client
from matters.models import Matter

from .models import EmailRecord
from .forms import OutboundEmailForm


WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"webhook-demo-test-secret").decode()
EMAIL_ID = "e8f9458b-a270-4c84-9d8c-d74d3e337b75"


@override_settings(
    MAIL_ENABLED=True,
    RESEND_API_KEY="test-key",
    RESEND_FROM_EMAIL="onboarding@resend.dev",
    RESEND_REPLY_TO="replies@example.test",
    RESEND_WEBHOOK_SECRET=WEBHOOK_SECRET,
    MAIL_ALLOWED_RECIPIENTS={"client@example.test", "forward@example.test"},
    MAIL_FORWARD_TO="forward@example.test",
    MAIL_MIN_INTERVAL_SECONDS=0,
)
class CorrespondenceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="employee", password="test-password")
        self.client_record = Client.objects.create(
            full_name="Cliente ficticio", email="client@example.test",
            created_by=self.user, updated_by=self.user,
        )
        self.other_client = Client.objects.create(
            full_name="Otro cliente", email="other@example.test",
            created_by=self.user, updated_by=self.user,
        )
        self.matter = Matter.objects.create(
            reference="TEST-1", title="Asunto ficticio", client=self.client_record,
            created_by=self.user, updated_by=self.user,
        )
        self.other_matter = Matter.objects.create(
            reference="TEST-2", title="Otro asunto", client=self.other_client,
            created_by=self.user, updated_by=self.user,
        )
        self.client.force_login(self.user)

    def signed_webhook(self, event=None):
        payload = json.dumps(event or {"type": "email.received", "data": {"email_id": EMAIL_ID}})
        message_id = "msg_" + uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        signature = Webhook(WEBHOOK_SECRET).sign(message_id, now, payload)
        return HttpClient().post(
            reverse("correspondence:webhook"), payload, content_type="application/json",
            HTTP_SVIX_ID=message_id, HTTP_SVIX_TIMESTAMP=str(int(now.timestamp())),
            HTTP_SVIX_SIGNATURE=signature,
        )

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "sent-1"})
    def test_send_records_only_accepted_mail_and_validates_relationship(self, mocked_send):
        data = {"client": self.client_record.pk, "matter": self.other_matter.pk, "subject": "Asunto", "body": "Texto"}
        response = self.client.post(reverse("correspondence:compose"), data)
        self.assertContains(response, "no corresponde")
        mocked_send.assert_not_called()
        data["matter"] = self.matter.pk
        response = self.client.post(reverse("correspondence:compose"), data)
        record = EmailRecord.objects.get()
        self.assertRedirects(response, reverse("correspondence:detail", args=[record.pk]))
        self.assertEqual(record.client, self.client_record)
        self.assertEqual(record.matter, self.matter)
        self.assertEqual(mocked_send.call_args.args[0]["to"], ["client@example.test"])
        self.assertEqual(mocked_send.call_args.args[0]["reply_to"], "replies@example.test")
        self.assertContains(self.client.get(response["Location"]), "entrega no confirmada")

    def test_compose_matter_choices_identify_their_client(self):
        html = str(OutboundEmailForm()["matter"])
        self.assertIn('data-client-field="client"', html)
        self.assertIn(f'<option value="{self.matter.pk}" data-client-id="{self.client_record.pk}"', html)
        self.assertIn(f'<option value="{self.other_matter.pk}" data-client-id="{self.other_client.pk}"', html)
        response = self.client.get(reverse("correspondence:compose"), {
            "client": self.client_record.pk, "matter": self.matter.pk,
        })
        self.assertEqual(str(response.context["form"]["matter"].value()), str(self.matter.pk))
        self.assertContains(response, "js/client_matter.js")

    @patch("correspondence.services.resend.Emails.send")
    def test_unapproved_or_unconfigured_send_is_blocked(self, mocked_send):
        data = {"client": self.other_client.pk, "subject": "Prueba", "body": "Contenido"}
        response = self.client.post(reverse("correspondence:compose"), data)
        self.assertContains(response, "no está autorizada")
        mocked_send.assert_not_called()
        self.assertFalse(EmailRecord.objects.exists())

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "forward-1"})
    @patch("correspondence.services.resend.Emails.Receiving.get")
    def test_signed_webhook_imports_once_and_requires_manual_association(self, mocked_get, mocked_send):
        mocked_get.return_value = {
            "from": "Supuesto remitente <client@example.test>",
            "to": ["replies@example.test"], "subject": "Respuesta",
            "text": "<script>alert(1)</script>",
        }
        self.assertEqual(self.signed_webhook().status_code, 200)
        self.assertEqual(self.signed_webhook().status_code, 200)
        mocked_get.assert_called_once()
        mocked_send.assert_called_once()
        email = EmailRecord.objects.get()
        self.assertIsNone(email.client)
        self.assertIsNone(email.matter)
        self.assertEqual(email.forward_status, EmailRecord.ForwardStatus.ACCEPTED)
        response = self.client.get(reverse("correspondence:detail", args=[email.pk]))
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")
        response = self.client.post(reverse("correspondence:detail", args=[email.pk]), {
            "client": self.client_record.pk, "matter": self.other_matter.pk,
        })
        self.assertContains(response, "Selecciona el cliente al que pertenece")
        self.client.post(reverse("correspondence:detail", args=[email.pk]), {
            "client": self.client_record.pk, "matter": self.matter.pk,
        })
        email.refresh_from_db()
        self.assertEqual(email.client, self.client_record)
        self.assertEqual(email.matter, self.matter)
        self.assertContains(self.client.get(reverse("clients:detail", args=[self.client_record.pk])), "Respuesta")
        self.assertContains(self.client.get(reverse("matters:detail", args=[self.matter.pk])), "Respuesta")

    @patch("correspondence.services.resend.Emails.Receiving.get")
    def test_webhook_rejects_invalid_signatures(self, mocked_get):
        response = HttpClient().post(reverse("correspondence:webhook"), "{}", content_type="application/json")
        self.assertEqual(response.status_code, 400)
        mocked_get.assert_not_called()
        self.assertFalse(EmailRecord.objects.exists())

    @patch("correspondence.services.resend.Emails.Receiving.get")
    @patch("correspondence.services.resend.Emails.send")
    def test_failed_forward_can_be_retried_without_reimport(self, mocked_send, mocked_get):
        mocked_get.return_value = {"from": "sender@example.test", "to": ["replies@example.test"], "subject": "Hola", "text": "Mensaje"}
        mocked_send.side_effect = [
            ResendError(code=500, error_type="test", message="failure", suggested_action="retry"),
            {"id": "forward-2"},
        ]
        self.assertEqual(self.signed_webhook().status_code, 200)
        email = EmailRecord.objects.get()
        self.assertEqual(email.forward_status, EmailRecord.ForwardStatus.FAILED)
        self.client.post(reverse("correspondence:retry_forward", args=[email.pk]))
        email.refresh_from_db()
        self.assertEqual(email.forward_status, EmailRecord.ForwardStatus.ACCEPTED)
        self.assertEqual(mocked_send.call_args_list[0].args[1], mocked_send.call_args_list[1].args[1])
        mocked_get.assert_called_once()

    def test_email_changes_require_csrf(self):
        client = HttpClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse("correspondence:compose"), {}).status_code, 403)

    @override_settings(MAIL_MIN_INTERVAL_SECONDS=30)
    @patch("correspondence.services.resend.Emails.send", return_value={"id": "first-email"})
    def test_server_side_rate_limit_blocks_repeated_sends(self, mocked_send):
        data = {"client": self.client_record.pk, "subject": "Asunto", "body": "Texto"}
        self.client.post(reverse("correspondence:compose"), data)
        response = self.client.post(reverse("correspondence:compose"), data)
        self.assertContains(response, "Espera unos segundos")
        mocked_send.assert_called_once()

    @patch("correspondence.services.resend.Emails.Receiving.get")
    @patch("correspondence.services.resend.Emails.send", return_value={"id": "forward-3"})
    def test_html_only_oversized_mail_is_converted_and_marked_as_truncated(self, mocked_send, mocked_get):
        mocked_get.return_value = {
            "from": "sender@example.test", "to": ["replies@example.test"],
            "subject": "Contenido largo", "text": None, "html": "<p>" + "x" * 25000 + "</p>",
        }
        self.assertEqual(self.signed_webhook().status_code, 200)
        email = EmailRecord.objects.get()
        self.assertTrue(email.body_truncated)
        self.assertTrue(email.body_converted)
        self.assertEqual(len(email.body), 20000)
        response = self.client.get(reverse("correspondence:detail", args=[email.pk]))
        self.assertContains(response, "El mensaje se ha recortado")
        self.assertContains(response, "contenido HTML se ha convertido")

    @patch("correspondence.services.resend.Emails.send", return_value={"id": "sent-2"})
    def test_cannot_reassign_matter_with_linked_email(self, mocked_send):
        self.client.post(reverse("correspondence:compose"), {
            "client": self.client_record.pk, "matter": self.matter.pk,
            "subject": "Asunto", "body": "Texto",
        })
        response = self.client.post(reverse("matters:edit", args=[self.matter.pk]), {
            "reference": self.matter.reference, "title": self.matter.title,
            "client": self.other_client.pk, "status": self.matter.status, "description": "",
        })
        self.assertContains(response, "correos vinculados")
        self.matter.refresh_from_db()
        self.assertEqual(self.matter.client, self.client_record)

    @patch("correspondence.views.send_message")
    def test_send_remains_recorded_if_matter_changes_during_provider_call(self, mocked_send):
        def reassign(*args, **kwargs):
            Matter.objects.filter(pk=self.matter.pk).update(client=self.other_client)
            return "sent-race"

        mocked_send.side_effect = reassign
        response = self.client.post(reverse("correspondence:compose"), {
            "client": self.client_record.pk, "matter": self.matter.pk,
            "subject": "Asunto", "body": "Texto",
        }, follow=True)
        self.assertContains(response, "no se ha vinculado al expediente")
        email = EmailRecord.objects.get()
        self.assertEqual(email.client, self.client_record)
        self.assertIsNone(email.matter)
