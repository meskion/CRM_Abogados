import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase
from django.urls import reverse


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

    @patch.dict(os.environ, {"DEMO_USERNAME": "demo_admin"}, clear=False)
    def test_seed_rejects_conflicting_usernames(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", verbosity=0)
        self.assertFalse(get_user_model().objects.exists())
