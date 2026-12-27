import os
import tempfile
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client as HttpClient, TestCase, override_settings
from django.urls import reverse

from documents.forms import DocumentForm
from documents.models import Document
from documents.validators import MAX_DOCUMENT_SIZE, validate_document_file
from matters.models import Matter

from .models import Client


class CrmWorkflowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.media_dir = tempfile.TemporaryDirectory()
        cls.media_settings = override_settings(MEDIA_ROOT=Path(cls.media_dir.name))
        cls.media_settings.enable()
        cls.addClassCleanup(cls.media_settings.disable)
        cls.addClassCleanup(cls.media_dir.cleanup)

    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="lawyer", password="test-pass-123")
        self.client.force_login(self.user)

    def create_client(self, name="Ana Pérez"):
        return Client.objects.create(
            full_name=name,
            email="ana@example.test",
            phone="+34 600 000 111",
            created_by=self.user,
            updated_by=self.user,
        )

    def test_private_pages_redirect_to_login(self):
        self.client.logout()

        response = self.client.get(reverse("clients:list"))

        self.assertRedirects(response, "/login/?next=/clients/")

    def test_seeded_demo_account_can_log_in(self):
        with patch.dict(
            os.environ,
            {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "fake-demo-password"},
        ):
            call_command("seed_demo", stdout=StringIO())

        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": "demo", "password": "fake-demo-password"},
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(Client.objects.count(), 20)
        self.assertEqual(Matter.objects.count(), 20)

    def test_client_can_be_created_edited_and_searched(self):
        response = self.client.post(
            reverse("clients:create"),
            {
                "full_name": "Ana Pérez",
                "email": "ana@example.test",
                "phone": "+34 600 000 111",
                "status": Client.Status.ACTIVE,
                "notes": "Ficha ficticia de prueba.",
            },
        )

        client = Client.objects.get(full_name="Ana Pérez")
        self.assertRedirects(response, reverse("clients:detail", args=[client.pk]))
        self.assertEqual(client.created_by, self.user)

        response = self.client.post(
            reverse("clients:edit", args=[client.pk]),
            {
                "full_name": "Ana Pérez Martín",
                "email": "ana@example.test",
                "phone": "+34 600 000 111",
                "status": Client.Status.ACTIVE,
                "notes": "",
            },
        )
        self.assertRedirects(response, reverse("clients:detail", args=[client.pk]))
        client.refresh_from_db()
        self.assertEqual(client.full_name, "Ana Pérez Martín")
        self.assertEqual(client.updated_by, self.user)

        response = self.client.get(reverse("clients:list"), {"q": "Pérez Martín"})
        self.assertContains(response, "Ana Pérez Martín")

    def test_client_search_returns_only_the_results_fragment_for_htmx(self):
        self.create_client()

        response = self.client.get(
            reverse("clients:list"),
            {"q": "Ana"},
            HTTP_HX_REQUEST="true",
        )

        self.assertTemplateUsed(response, "clients/_client_results.html")
        self.assertContains(response, "Ana Pérez")
        self.assertNotContains(response, "<html")

    def test_matter_is_linked_to_client_and_searchable(self):
        client = self.create_client()

        response = self.client.post(
            reverse("matters:create"),
            {
                "reference": "2026-099",
                "title": "Consulta de arrendamiento",
                "client": client.pk,
                "status": Matter.Status.OPEN,
                "description": "Asunto ficticio.",
            },
        )

        matter = Matter.objects.get(reference="2026-099")
        self.assertRedirects(response, reverse("matters:detail", args=[matter.pk]))
        self.assertEqual(matter.client, client)
        self.assertEqual(matter.created_by, self.user)

        response = self.client.get(reverse("matters:list"), {"q": "Ana Pérez"})
        self.assertContains(response, "2026-099")

    def test_document_upload_download_and_access_control(self):
        client = self.create_client()
        matter = Matter.objects.create(
            reference="2026-100",
            title="Revisión de contrato",
            client=client,
            created_by=self.user,
            updated_by=self.user,
        )
        upload = SimpleUploadedFile(
            "contrato.pdf",
            b"%PDF-1.4 contenido ficticio",
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("documents:upload"),
            {
                "client": client.pk,
                "matter": matter.pk,
                "title": "Contrato de ejemplo",
                "file": upload,
                "notes": "",
            },
        )

        document = Document.objects.get(title="Contrato de ejemplo")
        self.assertRedirects(response, reverse("documents:list"))
        self.assertEqual(document.client, client)
        self.assertEqual(document.matter, matter)
        self.assertEqual(document.uploaded_by, self.user)

        response = self.client.get(reverse("documents:download", args=[document.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        response.close()

        self.client.logout()
        response = self.client.get(reverse("documents:download", args=[document.pk]))
        self.assertRedirects(
            response,
            f"/login/?next=/documents/{document.pk}/download/",
        )

    def test_document_sharing_requires_expediente_and_can_be_revoked(self):
        client = self.create_client()
        matter = Matter.objects.create(reference="SHARE-1", title="Asunto", client=client,
                                       created_by=self.user, updated_by=self.user)
        upload = SimpleUploadedFile("prueba.txt", b"Documento ficticio", content_type="text/plain")
        response = self.client.post(reverse("documents:upload"), {
            "client": client.pk, "title": "Compartido", "file": upload, "visible_to_client": "on",
        })
        self.assertFormError(response.context["form"], "visible_to_client", "Selecciona un expediente para compartir el documento.")
        self.assertFalse(Document.objects.exists())
        response = self.client.post(reverse("documents:upload"), {
            "client": client.pk, "matter": matter.pk, "title": "Compartido",
            "file": SimpleUploadedFile("prueba.txt", b"Documento ficticio"), "visible_to_client": "on",
        })
        self.assertRedirects(response, reverse("documents:list"))
        document = Document.objects.get()
        self.assertTrue(document.visible_to_client)
        url = reverse("documents:visibility", args=[document.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = HttpClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url, {"visible_to_client": "0"}).status_code, 403)
        self.assertEqual(self.client.post(url, {"visible_to_client": "invalid"}).status_code, 404)
        self.client.post(url, {"visible_to_client": "0"})
        document.refresh_from_db()
        self.assertFalse(document.visible_to_client)
        self.client.post(url, {"visible_to_client": "1"})
        document.refresh_from_db()
        self.assertTrue(document.visible_to_client)
        document.matter = None
        document.visible_to_client = False
        document.save(update_fields=["matter", "visible_to_client"])
        self.client.post(url, {"visible_to_client": "1"})
        document.refresh_from_db()
        self.assertFalse(document.visible_to_client)

    def test_document_matter_choices_identify_their_client(self):
        client = self.create_client()
        other_client = self.create_client("Otro cliente")
        matters = [
            Matter.objects.create(reference=f"TEST-{index}", title="Asunto", client=owner,
                                  created_by=self.user, updated_by=self.user)
            for index, owner in enumerate((client, other_client))
        ]
        response = self.client.get(reverse("documents:upload"), {"client": client.pk})
        html = str(response.context["form"]["matter"])
        self.assertIn('data-client-field="client"', html)
        self.assertIn(f'<option value="{matters[0].pk}" data-client-id="{client.pk}"', html)
        self.assertIn(f'<option value="{matters[1].pk}" data-client-id="{other_client.pk}"', html)
        self.assertContains(response, "js/client_matter.js")
        self.assertIn('data-client-field="prefijo-client"', str(DocumentForm(prefix="prefijo")["matter"]))

    def test_document_rejects_unsupported_file_extension(self):
        client = self.create_client()
        upload = SimpleUploadedFile("program.exe", b"not an allowed document")

        response = self.client.post(
            reverse("documents:upload"),
            {
                "client": client.pk,
                "matter": "",
                "title": "Archivo no admitido",
                "file": upload,
                "notes": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Formato no admitido")
        self.assertFalse(Document.objects.exists())

    def test_document_validator_enforces_the_upload_size_limit(self):
        uploaded_file = SimpleNamespace(
            name="informe.pdf",
            size=MAX_DOCUMENT_SIZE + 1,
        )

        with self.assertRaisesMessage(ValidationError, "El archivo supera el límite de 10 MB."):
            validate_document_file(uploaded_file)

    def test_document_upload_rejects_a_matter_from_another_client(self):
        client = self.create_client()
        other_client = self.create_client("Bruno Díaz")
        matter = Matter.objects.create(
            reference="2026-101",
            title="Asunto de otro cliente",
            client=other_client,
            created_by=self.user,
            updated_by=self.user,
        )
        upload = SimpleUploadedFile("informe.txt", b"contenido inventado")

        response = self.client.post(
            reverse("documents:upload"),
            {
                "client": client.pk,
                "matter": matter.pk,
                "title": "Informe ficticio",
                "file": upload,
                "notes": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "no corresponde al cliente")
        self.assertFalse(Document.objects.exists())

    def test_missing_temporary_document_shows_a_clear_message(self):
        client = self.create_client()
        document = Document.objects.create(
            client=client,
            title="Archivo temporal",
            original_filename="temporal.txt",
            file=SimpleUploadedFile("temporal.txt", b"contenido de prueba"),
            uploaded_by=self.user,
        )
        document_path = Path(document.file.path)
        document_path.unlink()

        response = self.client.get(
            reverse("documents:download", args=[document.pk]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "El archivo ya no está disponible en esta demo temporal",
        )
