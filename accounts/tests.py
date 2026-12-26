import json
import os
import tempfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from docx import Document as WordDocument
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import Task
from budgets.models import Budget, BudgetLine
from clients.models import Client as CrmClient
from documents.file_access import open_document
from documents.models import Document
from matters.models import Matter


class UserManagementTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.admin = self.user_model.objects.create_user(
            username="admin", password="admin-password-123", is_staff=True
        )
        self.employee = self.user_model.objects.create_user(
            username="employee", password="employee-password-123"
        )
        self.client.force_login(self.admin)

    def user_data(self, username="new-user", **overrides):
        return {
            "username": username,
            "first_name": "Ejemplo",
            "last_name": "Ficticio",
            "email": "ejemplo@example.test",
            "role": "employee",
            "is_active": "true",
            "password1": "Strong-test-password-987",
            "password2": "Strong-test-password-987",
            **overrides,
        }

    def test_only_administrators_can_view_or_submit_management_pages(self):
        urls = [
            reverse("accounts:user_list"),
            reverse("accounts:user_create"),
            reverse("accounts:user_edit", args=[self.employee.pk]),
        ]
        self.assertContains(self.client.get(reverse("dashboard")), reverse("accounts:user_list"))
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.employee)
        self.assertNotContains(self.client.get(reverse("dashboard")), reverse("accounts:user_list"))
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, self.user_data()).status_code, 403)
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)
            self.assertEqual(self.client.post(url, self.user_data()).status_code, 302)

    def test_create_users_with_roles_and_hashed_passwords(self):
        for username, role in [("nuevo-empleado", "employee"), ("nuevo-admin", "admin")]:
            response = self.client.post(reverse("accounts:user_create"), self.user_data(username, role=role))
            self.assertRedirects(response, reverse("accounts:user_list"))
            user = self.user_model.objects.get(username=username)
            self.assertEqual(user.is_staff, role == "admin")
            self.assertTrue(user.is_active)
            self.assertTrue(user.check_password("Strong-test-password-987"))
            self.assertNotEqual(user.password, "Strong-test-password-987")

    def test_management_form_remains_in_spanish_with_english_browser(self):
        response = self.client.get(reverse("accounts:user_create"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, "Nombre de usuario")
        self.assertContains(response, "Su contraseña debe contener al menos")
        self.assertNotContains(response, "Your password must contain")

    def test_invalid_password_and_duplicate_username_are_rejected(self):
        for data in [
            self.user_data(password1="Strong-test-password-987", password2="different-password-987"),
            self.user_data(password1="short", password2="short"),
            self.user_data(username=self.employee.username),
        ]:
            response = self.client.post(reverse("accounts:user_create"), data)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertEqual(self.user_model.objects.count(), 2)

    def test_update_role_status_password_and_reactivate(self):
        edit_url = reverse("accounts:user_edit", args=[self.employee.pk])
        response = self.client.post(
            edit_url, self.user_data(self.employee.username, role="admin", is_active="false",
                                     password1="", password2="")
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.is_staff)
        self.assertFalse(self.employee.is_active)
        self.assertTrue(self.employee.check_password("employee-password-123"))
        self.assertFalse(Client().login(username=self.employee.username, password="employee-password-123"))

        response = self.client.post(edit_url, self.user_data(self.employee.username, role="admin"))
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.is_active)
        self.assertTrue(self.employee.is_staff)
        self.assertTrue(self.employee.check_password("Strong-test-password-987"))
        self.assertTrue(Client().login(username=self.employee.username, password="Strong-test-password-987"))

    def test_deactivating_a_user_revokes_existing_session(self):
        employee_client = Client()
        employee_client.force_login(self.employee)
        response = self.client.post(
            reverse("accounts:user_edit", args=[self.employee.pk]),
            self.user_data(self.employee.username, is_active="false", password1="", password2=""),
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.assertEqual(employee_client.get(reverse("dashboard")).status_code, 302)

    def test_changing_another_users_password_revokes_existing_session(self):
        employee_client = Client()
        employee_client.force_login(self.employee)
        response = self.client.post(
            reverse("accounts:user_edit", args=[self.employee.pk]), self.user_data(self.employee.username)
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.assertEqual(employee_client.get(reverse("dashboard")).status_code, 302)

    def test_last_active_admin_cannot_be_demoted_or_deactivated(self):
        url = reverse("accounts:user_edit", args=[self.admin.pk])
        for changes in [{"role": "employee"}, {"is_active": "false"}]:
            response = self.client.post(url, self.user_data(self.admin.username, password1="", password2="", **changes))
            self.assertContains(response, "Debe quedar al menos un administrador activo.")
            self.admin.refresh_from_db()
            self.assertTrue(self.admin.is_staff)
            self.assertTrue(self.admin.is_active)
        self.employee.is_staff = True
        self.employee.save()
        response = self.client.post(url, self.user_data(self.admin.username, role="employee", password1="", password2=""))
        self.assertRedirects(response, reverse("dashboard"))
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_staff)
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 403)

    def test_changing_own_password_keeps_session(self):
        response = self.client.post(
            reverse("accounts:user_edit", args=[self.admin.pk]),
            self.user_data(self.admin.username, role="admin"),
        )
        self.assertRedirects(response, reverse("accounts:user_list"))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("Strong-test-password-987"))
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 200)

    def test_superusers_cannot_be_modified_in_app(self):
        superuser = self.user_model.objects.create_superuser(username="root", password="root-password-123")
        url = reverse("accounts:user_edit", args=[superuser.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, self.user_data("root")).status_code, 403)
        self.assertContains(self.client.get(reverse("accounts:user_list")), "Gestión externa")
        self.assertTrue(self.user_model.objects.get(pk=superuser.pk).check_password("root-password-123"))

    def test_management_changes_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(reverse("accounts:user_create"), self.user_data()).status_code, 403)


class SeedDemoTests(TestCase):
    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_seeded_documents_are_readable_without_media_and_survive_reseeding(self):
        data_path = Path(__file__).parent / "management" / "data" / "demo.json"
        cases = json.loads(data_path.read_text(encoding="utf-8"))["clients"]
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            call_command("seed_demo", verbosity=0)
            self.assertEqual(Document.objects.count(), len(cases))
            for sample in cases:
                matter = Matter.objects.get(reference=sample["matter"]["reference"])
                document = matter.documents.get()
                self.assertEqual(document.client_id, matter.client_id)
                self.assertEqual(document.file.name, f"demo/{sample['key']}.docx")
                with open_document(document) as source:
                    word = WordDocument(source)
                    text = "\n".join(paragraph.text for paragraph in word.paragraphs)
                    table_text = " ".join(cell.text for table in word.tables for row in table.rows for cell in row.cells)
                self.assertIn("FICTICIO", text)
                self.assertIn(sample["matter"]["reference"], table_text)
                self.assertIn(sample["client"]["full_name"], table_text)
                self.assertGreater(len(text), 500)
            self.assertEqual(list(Path(directory).iterdir()), [])
            document = Matter.objects.get(reference="2026-001").documents.get()
            document.title = "Título modificado"
            document.save(update_fields=["title"])
            call_command("seed_demo", verbosity=0)
            document.refresh_from_db()
            self.assertEqual(document.title, "Título modificado")
            self.assertEqual(Document.objects.count(), len(cases))
            document.delete()
            call_command("seed_demo", verbosity=0)
            self.assertEqual(Document.objects.count(), len(cases))
            self.assertTrue(Matter.objects.get(reference="2026-001").documents.exists())

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_demo_document_download_and_assistant_read_use_packaged_file(self):
        from ai_assistant.document_text import extract_document

        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            call_command("seed_demo", verbosity=0)
            document = Matter.objects.get(reference="2026-001").documents.get()
            self.client.force_login(get_user_model().objects.get(username="demo"))
            for name, pk in (("clients:detail", document.client_id), ("matters:detail", document.matter_id)):
                self.assertContains(self.client.get(reverse(name, args=[pk])), '<span class="file-icon">DOCX</span>', html=True)
            response = self.client.get(reverse("documents:download", args=[document.pk]))
            self.assertEqual(response.status_code, 200)
            word = WordDocument(BytesIO(b"".join(response.streaming_content)))
            response.close()
            self.assertIn("Nota de revisión de facturas", "\n".join(p.text for p in word.paragraphs))
            self.assertIn("1.100,00", extract_document(document)["text"])
            unregistered = Document.objects.create(
                client=document.client, matter=document.matter, title="Otro",
                original_filename="otro.docx", file=document.file.name, uploaded_by=document.uploaded_by,
            )
            with self.assertRaises(FileNotFoundError):
                open_document(unregistered)

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo"}, clear=False)
    def test_seed_reports_a_missing_packaged_document_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "accounts.management.commands.seed_demo.DEMO_DOCUMENTS_DIR", Path(directory)
        ):
            with self.assertRaisesMessage(CommandError, "Falta el documento de demostración"):
                call_command("seed_demo", verbosity=0)
        self.assertFalse(CrmClient.objects.exists())
        self.assertFalse(Document.objects.exists())

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_seed_creates_complete_related_demo_data(self):
        call_command("seed_demo", verbosity=0)

        users = get_user_model().objects
        self.assertEqual(users.count(), 7)
        self.assertEqual(users.filter(is_staff=False).count(), 6)
        self.assertEqual(CrmClient.objects.count(), 20)
        self.assertEqual(Matter.objects.count(), 20)
        self.assertEqual(Budget.objects.count(), 20)
        self.assertEqual(Task.objects.count(), 60)
        for employee in users.filter(is_staff=False):
            tasks = Task.objects.filter(assignee=employee)
            self.assertTrue(employee.check_password("initial-test-password"))
            self.assertEqual(tasks.count(), 10)
            self.assertEqual(tasks.values("matter__client_id").distinct().count(), 10)
        for client in CrmClient.objects.all():
            client.full_clean()
            matter = client.matters.get()
            matter.full_clean()
            budget = matter.budgets.get()
            self.assertEqual(budget.client, client)
            self.assertTrue(budget.lines.exists())
            budget.full_clean()
            for line in budget.lines.all():
                line.full_clean()
            for task in Task.objects.filter(matter=matter):
                task.full_clean()
        self.assertEqual(set(Task.objects.values_list("status", flat=True)), set(Task.Status.values))
        self.assertEqual(set(Task.objects.values_list("priority", flat=True)), set(Task.Priority.values))
        self.assertTrue(self.client.login(username="demo_marta", password="initial-test-password"))
        self.assertContains(self.client.get(reverse("agenda:tasks")), "Analizar cláusulas de suministro")
        budget = Matter.objects.get(reference="2026-002").budgets.get()
        self.assertContains(self.client.get(reverse("budgets:detail", args=[budget.pk])), "Talleres Brisa")

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_seed_creates_accounts_once_and_preserves_existing_changes(self):
        call_command("seed_demo", verbosity=0)
        users = get_user_model().objects
        employee = users.get(username="demo")
        admin = users.get(username="demo_admin")
        self.assertFalse(employee.is_staff)
        self.assertTrue(admin.is_staff)
        self.assertTrue(employee.check_password("initial-test-password"))
        self.assertTrue(admin.check_password("initial-test-password"))

        employee.is_staff = True
        employee.is_active = False
        employee.set_password("changed-test-password")
        employee.save()
        admin.is_staff = False
        admin.is_active = False
        admin.set_password("other-changed-test-password")
        admin.save()
        call_command("seed_demo", verbosity=0)
        employee.refresh_from_db()
        admin.refresh_from_db()
        self.assertTrue(employee.is_staff)
        self.assertFalse(employee.is_active)
        self.assertTrue(employee.check_password("changed-test-password"))
        self.assertFalse(admin.is_staff)
        self.assertFalse(admin.is_active)
        self.assertTrue(admin.check_password("other-changed-test-password"))
        self.assertEqual(users.filter(username__in=["demo", "demo_admin"]).count(), 2)

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_repeated_seed_preserves_edited_objects_and_does_not_duplicate_them(self):
        call_command("seed_demo", verbosity=0)
        employee = get_user_model().objects.get(username="demo")
        employee.username = "renamed-demo"
        employee.save(update_fields=["username"])
        matter = Matter.objects.get(reference="2026-001")
        client = matter.client
        client.full_name = "Nombre modificado"
        client.save(update_fields=["full_name"])
        matter.reference = "EDITADO-001"
        matter.save(update_fields=["reference"])
        budget = matter.budgets.get()
        budget.notes = "Observaciones modificadas"
        budget.save(update_fields=["notes"])
        task = Task.objects.filter(matter=matter).first()
        task.title = "Tarea modificada"
        task.save(update_fields=["title"])
        original_due_date = task.due_date
        original_budget_date = budget.date
        line_count = BudgetLine.objects.count()

        with patch("accounts.management.commands.seed_demo.timezone.localdate", return_value=timezone.localdate() + timedelta(days=30)):
            call_command("seed_demo", verbosity=0)

        self.assertEqual(get_user_model().objects.count(), 7)
        self.assertFalse(get_user_model().objects.filter(username="demo").exists())
        self.assertEqual(CrmClient.objects.count(), 20)
        self.assertEqual(Matter.objects.count(), 20)
        self.assertEqual(Budget.objects.count(), 20)
        self.assertEqual(BudgetLine.objects.count(), line_count)
        self.assertEqual(Task.objects.count(), 60)
        client.refresh_from_db()
        matter.refresh_from_db()
        budget.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(client.full_name, "Nombre modificado")
        self.assertEqual(matter.reference, "EDITADO-001")
        self.assertEqual(budget.notes, "Observaciones modificadas")
        self.assertEqual(task.title, "Tarea modificada")
        self.assertEqual(task.due_date, original_due_date)
        self.assertEqual(budget.date, original_budget_date)

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_seed_adopts_existing_legacy_records_without_changing_them(self):
        employee = get_user_model().objects.create_user(username="demo", password="old-password")
        client = CrmClient.objects.create(
            full_name="Lucía Martín Ríos", notes="Conservar", created_by=employee, updated_by=employee
        )
        matter = Matter.objects.create(
            reference="2026-001", title="Asunto modificado", client=client,
            created_by=employee, updated_by=employee,
        )

        call_command("seed_demo", verbosity=0)

        self.assertEqual(CrmClient.objects.count(), 20)
        self.assertEqual(Matter.objects.count(), 20)
        self.assertEqual(client.matters.get(), matter)
        self.assertEqual(matter.budgets.get().client, client)
        client.refresh_from_db()
        matter.refresh_from_db()
        employee.refresh_from_db()
        self.assertEqual(client.notes, "Conservar")
        self.assertEqual(matter.title, "Asunto modificado")
        self.assertTrue(employee.check_password("old-password"))

    @patch.dict(os.environ, {"DEMO_USERNAME": "mi_demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_custom_demo_username_receives_tasks(self):
        call_command("seed_demo", verbosity=0)
        self.assertEqual(Task.objects.filter(assignee__username="mi_demo").count(), 10)
        self.assertFalse(get_user_model().objects.filter(username="demo").exists())

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_seed_recreates_deleted_task_without_duplicating_other_records(self):
        call_command("seed_demo", verbosity=0)
        task = Task.objects.get(matter__reference="2026-001", assignee__username="demo")
        title = task.title
        task.delete()

        call_command("seed_demo", verbosity=0)

        self.assertEqual(Task.objects.count(), 60)
        self.assertTrue(Task.objects.filter(matter__reference="2026-001", title=title).exists())
        self.assertEqual(Budget.objects.count(), 20)

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "initial-test-password"}, clear=False)
    def test_seed_rolls_back_if_a_new_demo_reference_already_belongs_to_another_matter(self):
        user = get_user_model().objects.create_user(username="other", password="old-password")
        client = CrmClient.objects.create(full_name="Otro cliente", created_by=user, updated_by=user)
        Matter.objects.create(
            reference="DEMO-003", title="Expediente existente", client=client,
            created_by=user, updated_by=user,
        )

        with self.assertRaisesMessage(CommandError, "DEMO-003"):
            call_command("seed_demo", verbosity=0)

        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(CrmClient.objects.count(), 1)
        self.assertEqual(Matter.objects.count(), 1)
        self.assertFalse(Budget.objects.exists())
        self.assertFalse(Task.objects.exists())

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo_admin"}, clear=False)
    def test_seed_rejects_conflicting_usernames(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", verbosity=0)
        self.assertFalse(get_user_model().objects.exists())

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo_marta"}, clear=False)
    def test_seed_rejects_conflicting_employee_username(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", verbosity=0)
        self.assertFalse(get_user_model().objects.exists())
