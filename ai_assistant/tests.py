import json
import tempfile
import uuid
from datetime import datetime, timezone as datetime_timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client as HttpClient, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from fastmcp import Client
from docx import Document as WordDocument
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from agenda.models import Event, Task
from budgets.models import Budget, BudgetLine
from clients.models import Client as ClientRecord
from documents.models import Document
from matters.models import Matter
from portal.models import PortalAccount

from .mcp_tools import build_server
from .models import DailyUsage, ToolAction
from .services import AssistantError, ChatError, chat, request_model


class AssistantStaticFilesTests(SimpleTestCase):
    def test_production_collectstatic_includes_chat_libraries(self):
        storages = {
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
        }
        with tempfile.TemporaryDirectory() as directory, self.settings(STATIC_ROOT=directory, STORAGES=storages):
            call_command("collectstatic", interactive=False, verbosity=0)
            manifest = json.loads((Path(directory) / "staticfiles.json").read_text(encoding="utf-8"))
            for name in ("vendor/marked.umd.js", "vendor/purify.min.js", "js/ai_chat.js"):
                self.assertIn(name, manifest["paths"])
                self.assertTrue((Path(directory) / manifest["paths"][name]).is_file())


@override_settings(GEMINI_API_KEY="test-key", GEMINI_PAID_TERMS_CONFIRMED=True)
class AssistantTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="employee", password="test-password")
        self.other = get_user_model().objects.create_user(username="other", password="test-password")
        self.client_record = ClientRecord.objects.create(
            full_name="Alicia Ejemplo", email="alicia@example.test", phone="600123456",
            created_by=self.user, updated_by=self.user,
        )
        self.matter = Matter.objects.create(
            reference="FAKE-123", title="Consulta de Alicia Ejemplo", description="Correo alicia@example.test",
            client=self.client_record, created_by=self.user, updated_by=self.user,
        )
        self.other_matter = Matter.objects.create(
            reference="FAKE-456", title="Otro asunto", client=self.client_record,
            created_by=self.user, updated_by=self.user,
        )
        self.client.force_login(self.user)
        self.url = reverse("ai_assistant:message")

    def call_tool(self, name, args, request_id=None):
        async def run():
            async with Client(build_server(self.user.pk, self.matter.pk, request_id or uuid.uuid4())) as client:
                return await client.call_tool(name, args)
        return async_to_sync(run)().data

    def test_scoped_read_and_anonymization(self):
        result = self.call_tool("get_matter", {})
        self.assertNotIn("Alicia", json.dumps(result))
        self.assertNotIn("alicia@example.test", json.dumps(result))
        self.assertNotIn("FAKE-123", json.dumps(result))
        self.assertEqual(result["status"], "Abierto")

    def test_tasks_are_scoped_validated_and_idempotent(self):
        own = Task.objects.create(
            title="Propia", matter=self.matter, assignee=self.user, due_date=timezone.localdate(),
            created_by=self.user, updated_by=self.user,
        )
        other = Task.objects.create(
            title="Ajena", matter=self.matter, assignee=self.other, due_date=timezone.localdate(),
            created_by=self.other, updated_by=self.other,
        )
        outside = Task.objects.create(
            title="Otro expediente", matter=self.other_matter, assignee=self.user, due_date=timezone.localdate(),
            created_by=self.user, updated_by=self.user,
        )
        for task in (other, outside):
            self.assertIn("error", self.call_tool("update_task", {"task_id": task.pk, "status": "completed"}))
        self.assertIn("error", self.call_tool("update_task", {"task_id": own.pk, "status": "invalid"}))
        self.assertEqual(self.call_tool("update_task", {"task_id": own.pk, "status": "completed"})["id"], own.pk)
        own.refresh_from_db()
        self.assertEqual(own.status, Task.Status.COMPLETED)
        request_id = uuid.uuid4()
        args = {"title": "Preparar escrito", "due_date": "2027-01-04"}
        first = self.call_tool("create_task", args, request_id)
        self.assertEqual(self.call_tool("create_task", args, request_id), first)
        self.assertEqual(Task.objects.filter(title="Preparar escrito", assignee=self.user).count(), 1)
        self.assertEqual(ToolAction.objects.filter(request_id=request_id).count(), 1)

    def test_events_enforce_owner_and_form_validation(self):
        self.assertIn("error", self.call_tool("create_event", {
            "title": "Plazo", "kind": "deadline", "starts_at": "2027-01-04T10:00", "ends_at": "2027-01-04T11:00",
        }))
        result = self.call_tool("create_event", {
            "title": "Cita", "kind": "appointment", "starts_at": "2027-01-04T10:00",
        })
        event = Event.objects.get(pk=result["id"])
        self.assertEqual(event.assignee, self.user)
        self.assertIn("error", self.call_tool("update_event", {"event_id": event.pk, "ends_at": "2027-01-04T09:00"}))

    def test_documents_only_from_selected_matter_and_missing_file(self):
        document = Document.objects.create(
            client=self.client_record, matter=self.matter, title="Prueba", original_filename="prueba.txt",
            file="documents/archivo-que-no-existe.txt", uploaded_by=self.user,
        )
        self.assertIn("error", self.call_tool("read_document", {"document_id": document.pk}))
        document.matter = self.other_matter
        document.save()
        self.assertIn("no encontrado", self.call_tool("read_document", {"document_id": document.pk})["error"])

    def test_extracts_supported_documents_and_indicates_unreadable_pdf(self):
        word = WordDocument()
        word.add_paragraph("Texto de Alicia Ejemplo")
        word_bytes = BytesIO()
        word.save(word_bytes)
        pdf = PdfWriter()
        page = pdf.add_blank_page(width=100, height=100)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 50 Td (Texto de Alicia Ejemplo) Tj ET")
        page[NameObject("/Contents")] = pdf._add_object(stream)
        pdf_bytes = BytesIO()
        pdf.write(pdf_bytes)
        cases = [
            ("prueba.txt", b"Texto de Alicia Ejemplo", True),
            ("prueba.docx", word_bytes.getvalue(), True),
            ("prueba.eml", b"Content-Type: text/plain; charset=utf-8\r\n\r\nTexto de Alicia Ejemplo", True),
            ("prueba.pdf", pdf_bytes.getvalue(), True),
            ("prueba.doc", b"no compatible", False),
        ]
        with tempfile.TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            for name, content, readable in cases:
                document = Document.objects.create(
                    client=self.client_record, matter=self.matter, title="Prueba", original_filename=name,
                    file=SimpleUploadedFile(name, content), uploaded_by=self.user,
                )
                result = self.call_tool("read_document", {"document_id": document.pk})
                if readable:
                    self.assertIn("Texto de", result["text"])
                    self.assertNotIn("Alicia", result["text"])
                else:
                    self.assertIn("error", result)

    def test_related_data_limits_budget_lines_and_long_text(self):
        budget = Budget.objects.create(
            client=self.client_record, matter=self.matter, notes="x" * 800,
            created_by=self.user, updated_by=self.user,
        )
        BudgetLine.objects.bulk_create([
            BudgetLine(budget=budget, description=f"Concepto {index}", quantity=1, unit_price=10)
            for index in range(21)
        ])
        result = self.call_tool("list_related", {})
        self.assertEqual(len(result["budgets"][0]["lines"]), 20)
        self.assertTrue(result["budgets"][0]["lines_truncated"])
        self.assertIn("[texto truncado]", result["budgets"][0]["notes"])
        self.assertIn("20 líneas", result["limits"])

    def test_widget_is_outside_mobile_sidebar(self):
        response = self.client.get(reverse("dashboard"))
        html = response.content.decode()
        self.assertGreater(html.index('id="assistant-widget"'), html.index("</aside>"))

    @patch("ai_assistant.services.request_model")
    def test_chat_uses_actual_mcp_tools_and_reports_completed_actions(self, model):
        model.side_effect = [
            ({"role": "model", "parts": [{"functionCall": {
                "name": "create_task", "args": {"title": "Llamar", "due_date": "2027-01-04"},
            }}]}, "STOP"),
            ({"role": "model", "parts": [{"text": "Tarea creada."}]}, "STOP"),
        ]
        result = chat(self.user.pk, self.matter, uuid.uuid4(), "Crea una tarea", [])
        self.assertEqual(result["answer"], "Tarea creada.")
        self.assertEqual(result["actions"][0]["action"], "tarea creada")
        self.assertTrue(Task.objects.filter(title="Llamar", assignee=self.user).exists())
        declarations = model.call_args_list[0].args[1]
        self.assertIn("get_matter", [item["name"] for item in declarations])

    @patch("ai_assistant.services.request_model")
    def test_action_is_reported_when_followup_model_request_fails(self, model):
        model.side_effect = [
            ({"role": "model", "parts": [{"functionCall": {
                "name": "create_task", "args": {"title": "Llamar", "due_date": "2027-01-04"},
            }}]}, "STOP"),
            AssistantError("Proveedor no disponible."),
        ]
        with self.assertRaises(ChatError) as error:
            chat(self.user.pk, self.matter, uuid.uuid4(), "Crea una tarea", [])
        self.assertEqual(error.exception.actions[0]["action"], "tarea creada")

    @patch("ai_assistant.services.request_model")
    def test_action_is_reported_after_unexpected_followup_error(self, model):
        model.side_effect = [
            ({"role": "model", "parts": [{"functionCall": {
                "name": "create_task", "args": {"title": "Preparar", "due_date": "2027-01-04"},
            }}]}, "STOP"),
            RuntimeError("error ficticio"),
        ]
        with self.assertRaises(ChatError) as error:
            chat(self.user.pk, self.matter, uuid.uuid4(), "Crea una tarea", [])
        self.assertEqual(error.exception.actions[0]["action"], "tarea creada")

    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_provider_disabled_and_quota(self, connection):
        with self.settings(GEMINI_PAID_TERMS_CONFIRMED=False):
            with self.assertRaises(AssistantError):
                request_model([], [])
        connection.assert_not_called()
        DailyUsage.objects.create(date=timezone.localdate(), attempts=500)
        with self.assertRaises(AssistantError):
            request_model([], [])
        connection.assert_not_called()

    @override_settings(TIME_ZONE="Europe/Madrid")
    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_model_receives_fresh_local_datetime_for_relative_dates(self, connection):
        response = MagicMock(status=200)
        response.read.return_value = json.dumps({"candidates": [{"finishReason": "STOP", "content": {
            "role": "model", "parts": [{"text": "De acuerdo."}],
        }}]}).encode()
        connection.return_value.getresponse.return_value = response
        instants = [
            datetime(2026, 12, 31, 22, 59, tzinfo=datetime_timezone.utc),
            datetime(2026, 12, 31, 23, 1, tzinfo=datetime_timezone.utc),
            datetime(2027, 6, 1, 10, 0, tzinfo=datetime_timezone.utc),
        ]
        with patch("ai_assistant.services.timezone.now", side_effect=instants):
            for _ in instants:
                request_model([{"role": "user", "parts": [{"text": "Crea una tarea para mañana"}]}], [])
        bodies = [json.loads(call.kwargs["body"]) for call in connection.return_value.request.call_args_list]
        instructions = [body["systemInstruction"]["parts"][0]["text"] for body in bodies]
        for instruction, expected in zip(instructions, (
            "2026-12-31T23:59:00+01:00",
            "2027-01-01T00:01:00+01:00",
            "2027-06-01T12:00:00+02:00",
        )):
            self.assertIn(expected, instruction)
            self.assertIn("Europe/Madrid", instruction)

    @patch("ai_assistant.services.http.client.HTTPSConnection")
    def test_gemini_roundtrip_sends_only_pseudonymized_tool_results(self, connection):
        first = MagicMock(status=200)
        first.read.return_value = json.dumps({"candidates": [{"finishReason": "STOP", "content": {
            "role": "model", "parts": [{"functionCall": {"name": "get_matter", "args": {}}}],
        }}]}).encode()
        second = MagicMock(status=200)
        second.read.return_value = json.dumps({"candidates": [{"finishReason": "STOP", "content": {
            "role": "model", "parts": [{"text": "El asunto está abierto."}],
        }}]}).encode()
        connection.return_value.getresponse.side_effect = [first, second]
        result = chat(self.user.pk, self.matter, uuid.uuid4(), "Resume el caso de Alicia", [])
        self.assertIn("abierto", result["answer"])
        requests = connection.return_value.request.call_args_list
        self.assertEqual(len(requests), 2)
        body = json.loads(requests[1].kwargs["body"])
        self.assertNotIn("Alicia", json.dumps(body))
        self.assertNotIn("alicia@example.test", json.dumps(body))
        self.assertEqual(DailyUsage.objects.get().attempts, 2)

    @patch("ai_assistant.views.chat")
    def test_message_uses_signed_history_bound_to_user_and_matter(self, mocked_chat):
        mocked_chat.return_value = {"answer": "Respuesta ficticia.", "actions": []}
        data = {"matter": self.matter.pk, "question": "Pregunta de Alicia", "request_id": str(uuid.uuid4())}
        response = self.client.post(self.url, json.dumps(data), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        token = response.json()["history"]
        data.update({"matter": self.other_matter.pk, "history": token})
        self.assertEqual(self.client.post(self.url, json.dumps(data), content_type="application/json").status_code, 400)
        data.update({"matter": self.matter.pk})
        self.assertEqual(self.client.post(self.url, json.dumps(data), content_type="application/json").status_code, 200)
        history = mocked_chat.call_args.args[-1]
        self.assertNotIn("Alicia", json.dumps(history))

    def test_endpoints_require_login_csrf_and_exclude_portal(self):
        visitor = HttpClient(enforce_csrf_checks=True)
        self.assertEqual(visitor.get(reverse("ai_assistant:matters")).status_code, 302)
        visitor.force_login(self.user)
        self.assertEqual(visitor.post(self.url, data="{}", content_type="application/json").status_code, 403)
        portal_user = get_user_model().objects.create_user(username="portal")
        PortalAccount.objects.create(user=portal_user, client=self.client_record, email="alicia@example.test")
        visitor.force_login(portal_user)
        self.assertRedirects(visitor.get(reverse("ai_assistant:matters")), reverse("portal:home"))
        with self.assertRaises(PermissionError):
            async_to_sync(self._portal_tool)(portal_user.pk)

    async def _portal_tool(self, user_id):
        async with Client(build_server(user_id, self.matter.pk, uuid.uuid4())) as client:
            result = await client.call_tool("get_matter", {}, raise_on_error=False)
            if result.is_error:
                raise PermissionError
