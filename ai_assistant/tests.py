import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client as HttpClient, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from matters.models import Matter
from portal.models import PortalAccount

from .models import DailyUsage
from .services import AssistantError, SYSTEM_INSTRUCTION, generate_response


@override_settings(GEMINI_API_KEY="test-key", GEMINI_PAID_TERMS_CONFIRMED=True)
class AssistantTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="employee", password="test-password")
        self.client_record = Client.objects.create(
            full_name="Alicia Ejemplo", email="alicia@example.test", phone="600123456",
            created_by=self.user, updated_by=self.user,
        )
        self.matter = Matter.objects.create(
            reference="FAKE-123", title="Consulta de Alicia Ejemplo",
            description="Alicia contactó por alicia@example.test o 600123456. DNI 12345678X.",
            client=self.client_record, created_by=self.user, updated_by=self.user,
        )
        self.url = reverse("ai_assistant:home")
        self.client.force_login(self.user)

    def prepare(self, **kwargs):
        data = {"action": "prepare", "matter": self.matter.pk, "question": "Resume el caso de Alicia."}
        data.update(kwargs)
        return self.client.post(self.url, data)

    def send(self, **kwargs):
        token = self.prepare().context["review_form"].initial["review_token"]
        data = {"action": "send", "matter": self.matter.pk, "payload": "Consulta revisada", "confirmed": "on", "review_token": token}
        data.update(kwargs)
        return self.client.post(self.url, data)

    def test_preview_anonymizes_and_never_calls_provider(self):
        with patch("ai_assistant.services.http.client.HTTPSConnection") as connection:
            response = self.prepare()
        connection.assert_not_called()
        payload = response.context["review_form"].initial["payload"]
        for value in ["Alicia", "Ejemplo", "alicia@example.test", "600123456", "12345678X", "FAKE-123"]:
            self.assertNotIn(value, payload)
        self.assertIn("[dato oculto]", payload)
        self.assertIn("Abierto", payload)
        self.assertContains(response, "Revisa el envío a Google")
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_preview_redacts_history_and_requires_existing_matter(self):
        response = self.prepare(history="Pregunta anterior sobre Alicia y otro@example.test.")
        payload = response.context["review_form"].initial["payload"]
        self.assertNotIn("Alicia", payload)
        self.assertNotIn("otro@example.test", payload)
        self.assertIn("matter", self.prepare(matter=999999).context["question_form"].errors)

    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_send_only_reviewed_text_and_keep_history_in_page(self, connection):
        result = connection.return_value.getresponse.return_value
        result.status = 200
        result.read.return_value = json.dumps({
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "Borrador de ejemplo"}]}}],
        }).encode()
        response = self.send(payload="Texto editado y revisado")
        self.assertContains(response, "Borrador de ejemplo")
        history = response.context["question_form"].initial["history"]
        self.assertIn("Texto editado y revisado", history)
        self.assertIn("Borrador de ejemplo", history)
        request = connection.return_value.request.call_args
        body = json.loads(request.kwargs["body"])
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "Texto editado y revisado")
        self.assertEqual(body["systemInstruction"]["parts"][0]["text"], SYSTEM_INSTRUCTION)
        self.assertNotIn("Alicia", json.dumps(body))
        self.assertEqual(DailyUsage.objects.get(date=timezone.localdate()).attempts, 1)

    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_missing_confirmation_and_invalid_matter_never_call_provider(self, connection):
        self.assertContains(self.send(confirmed=""), "obligatorio")
        self.assertIn("matter", self.send(matter=999999).context["review_form"].errors)
        self.assertContains(self.send(review_token="alterado"), "no es válida")
        connection.assert_not_called()
        self.assertFalse(DailyUsage.objects.exists())

    @override_settings(GEMINI_PAID_TERMS_CONFIRMED=False)
    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_disabled_without_paid_confirmation(self, connection):
        self.assertContains(self.client.get(self.url), "desactivado")
        self.assertContains(self.send(), "desactivado")
        self.assertFalse(DailyUsage.objects.exists())
        connection.assert_not_called()

    @override_settings(GEMINI_API_KEY="")
    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_disabled_without_key(self, connection):
        self.assertContains(self.send(), "desactivado")
        self.assertFalse(DailyUsage.objects.exists())
        connection.assert_not_called()

    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_daily_limit_counts_failed_attempts_and_blocks_twenty_first(self, connection):
        connection.return_value.getresponse.return_value.status = 429
        DailyUsage.objects.create(date=timezone.localdate(), attempts=19)
        self.assertContains(self.send(), "no ha aceptado")
        self.assertEqual(DailyUsage.objects.get().attempts, 20)
        self.assertContains(self.send(), "límite global")
        self.assertEqual(connection.call_count, 1)

    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_provider_failure_and_malformed_response_are_explicit(self, connection):
        connection.return_value.request.side_effect = TimeoutError()
        with self.assertRaises(AssistantError):
            generate_response("texto ficticio")
        connection.return_value.request.side_effect = None
        result = connection.return_value.getresponse.return_value
        result.status = 200
        result.read.return_value = b'{"candidates": []}'
        with self.assertRaises(AssistantError):
            generate_response("texto ficticio")

    def test_login_portal_and_csrf_protections(self):
        visitor = HttpClient(enforce_csrf_checks=True)
        self.assertRedirects(visitor.get(self.url), f"{reverse('login')}?next={self.url}")
        visitor.force_login(self.user)
        self.assertEqual(visitor.post(self.url, {"action": "send"}).status_code, 403)
        portal_user = get_user_model().objects.create_user(username="portal")
        PortalAccount.objects.create(user=portal_user, client=self.client_record, email="alicia@example.test")
        visitor.force_login(portal_user)
        self.assertRedirects(visitor.get(self.url), reverse("portal:home"))
        self.assertFalse(DailyUsage.objects.exists())
