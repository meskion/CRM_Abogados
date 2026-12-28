from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from matters.models import Matter, MatterNumberSequence


class AutomaticMatterNumberTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="lawyer", password="password")
        self.client.force_login(self.user)
        self.customer = Client.objects.create(full_name="Cliente", created_by=self.user, updated_by=self.user)
        self.data = {"client": self.customer.pk, "title": "Nuevo asunto", "status": Matter.Status.OPEN}

    def matter(self, reference, deleted=False):
        return Matter.all_objects.create(
            reference=reference, title="Existente", client=self.customer,
            created_by=self.user, updated_by=self.user,
            deleted_at=timezone.now() if deleted else None,
        )

    @patch("django.utils.timezone.localdate")
    def test_create_uses_next_number_including_deleted_and_ignores_submitted_reference(self, localdate):
        localdate.return_value = date(2026, 12, 28)
        self.matter("2026-019")
        deleted = self.matter("2026-021", deleted=True)
        self.matter("2025-999")
        self.matter("DEMO-999")
        response = self.client.post(reverse("matters:create"), {**self.data, "reference": deleted.reference})
        created = Matter.objects.get(title="Nuevo asunto")
        self.assertRedirects(response, reverse("matters:detail", args=[created.pk]))
        self.assertEqual(created.reference, "2026-022")
        response = self.client.post(reverse("matters:create"), {**self.data, "title": "Segundo"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Matter.objects.get(title="Segundo").reference, "2026-023")

    @patch("django.utils.timezone.localdate")
    def test_new_year_starts_new_sequence_and_numbers_can_exceed_three_digits(self, localdate):
        self.matter("2026-999")
        localdate.return_value = date(2026, 12, 31)
        self.client.post(reverse("matters:create"), self.data)
        self.assertTrue(Matter.objects.filter(reference="2026-1000").exists())
        localdate.return_value = date(2027, 1, 1)
        self.client.post(reverse("matters:create"), {**self.data, "title": "Año nuevo"})
        self.assertEqual(Matter.objects.get(title="Año nuevo").reference, "2027-001")

    def test_reference_is_not_editable_even_with_forged_post(self):
        matter = self.matter("2026-001")
        url = reverse("matters:edit", args=[matter.pk])
        self.assertNotContains(self.client.get(url), 'name="reference"')
        response = self.client.post(url, {**self.data, "reference": "2026-500"})
        self.assertEqual(response.status_code, 302)
        matter.refresh_from_db()
        self.assertEqual(matter.reference, "2026-001")

    @patch("django.utils.timezone.localdate", return_value=date(2026, 1, 1))
    def test_exhausted_sequence_displays_error_without_creating_matter(self, localdate):
        self.matter("2026-9223372036854775807")
        response = self.client.post(reverse("matters:create"), self.data)
        self.assertContains(response, "No quedan números de expediente disponibles")
        self.assertFalse(Matter.objects.filter(title="Nuevo asunto").exists())

    @patch("django.utils.timezone.localdate", return_value=date(2026, 1, 1))
    def test_failed_creation_does_not_consume_number(self, localdate):
        with patch("matters.numbering.Matter.save", side_effect=ValidationError("No se pudo guardar.")):
            response = self.client.post(reverse("matters:create"), self.data)
        self.assertContains(response, "No se pudo guardar.")
        self.assertFalse(MatterNumberSequence.objects.filter(year=2026).exists())
        self.client.post(reverse("matters:create"), self.data)
        self.assertTrue(Matter.objects.filter(reference="2026-001").exists())

    @patch("django.utils.timezone.localdate", return_value=date(2026, 1, 1))
    def test_number_is_not_reused_if_record_is_physically_removed(self, localdate):
        self.client.post(reverse("matters:create"), self.data)
        Matter.objects.get(reference="2026-001").delete()
        self.client.post(reverse("matters:create"), self.data)
        self.assertTrue(Matter.objects.filter(reference="2026-002").exists())


class ConcurrentMatterNumberTests(TransactionTestCase):
    def test_simultaneous_creations_get_distinct_numbers(self):
        from .numbering import create_numbered_matter

        if connection.vendor == "sqlite" and connection.is_in_memory_db():
            self.skipTest("SQLite en memoria no permite esperar por bloqueos entre conexiones.")
        user = get_user_model().objects.create_user(username="concurrent")
        customer = Client.objects.create(full_name="Cliente", created_by=user, updated_by=user)
        barrier = Barrier(8)

        def create(number):
            close_old_connections()
            try:
                matter = Matter(title=f"Asunto {number}", client_id=customer.pk,
                                created_by_id=user.pk, updated_by_id=user.pk)
                barrier.wait(timeout=10)
                return create_numbered_matter(matter).reference
            finally:
                close_old_connections()

        with patch("django.utils.timezone.localdate", return_value=date(2026, 1, 1)):
            with ThreadPoolExecutor(max_workers=8) as executor:
                references = list(executor.map(create, range(8)))
        self.assertEqual(set(references), {f"2026-{number:03d}" for number in range(1, 9)})
