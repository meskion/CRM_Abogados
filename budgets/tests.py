from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client as HttpClient, TestCase
from django.urls import reverse

from clients.models import Client
from matters.models import Matter

from .models import Budget, BudgetLine
from .forms import BudgetForm


class BudgetTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="abogada", password="testing-password")
        self.other_user = users.objects.create_user(username="empleado", password="testing-password")
        self.client.force_login(self.user)
        self.customer = Client.objects.create(full_name="Cliente ficticio", created_by=self.user, updated_by=self.user)
        self.other_customer = Client.objects.create(full_name="Otro cliente", created_by=self.user, updated_by=self.user)
        self.matter = Matter.objects.create(reference="DEMO-1", title="Asunto", client=self.customer, created_by=self.user, updated_by=self.user)
        self.other_matter = Matter.objects.create(reference="DEMO-2", title="Otro asunto", client=self.other_customer, created_by=self.user, updated_by=self.user)

    def data(self, **overrides):
        return {
            "client": str(self.customer.pk),
            "matter": str(self.matter.pk),
            "date": "2026-12-24",
            "status": Budget.Status.DRAFT,
            "vat_rate": "21.00",
            "notes": "Notas ficticias",
            "lines-TOTAL_FORMS": "2",
            "lines-INITIAL_FORMS": "0",
            "lines-MIN_NUM_FORMS": "1",
            "lines-MAX_NUM_FORMS": "50",
            "lines-0-description": "Consulta",
            "lines-0-quantity": "0.50",
            "lines-0-unit_price": "10.01",
            "lines-1-description": "Escrito",
            "lines-1-quantity": "2.00",
            "lines-1-unit_price": "12.35",
            **overrides,
        }

    def create_budget(self):
        response = self.client.post(reverse("budgets:create"), self.data())
        self.assertEqual(response.status_code, 302)
        return Budget.objects.get()

    def test_create_calculates_rounded_lines_iva_and_total(self):
        budget = self.create_budget()
        self.assertEqual(budget.reference, "PRE-000001")
        self.assertEqual([line.amount for line in budget.lines.all()], [Decimal("5.01"), Decimal("24.70")])
        self.assertEqual(budget.subtotal, Decimal("29.71"))
        self.assertEqual(budget.vat_amount, Decimal("6.24"))
        self.assertEqual(budget.total, Decimal("35.95"))
        self.assertEqual(budget.created_by, self.user)
        response = self.client.get(reverse("budgets:detail", args=[budget.pk]), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, "29,71 €")
        self.assertContains(response, "6,24 €")
        self.assertContains(response, "35,95 €")
        self.assertContains(response, "Presupuesto ficticio")
        response = self.client.get(reverse("budgets:print", args=[budget.pk]))
        self.assertContains(response, "35,95 €")
        self.assertContains(response, "Imprimir")

    def test_optional_matter_and_zero_vat(self):
        response = self.client.post(reverse("budgets:create"), self.data(matter="", vat_rate="0"))
        self.assertEqual(response.status_code, 302)
        budget = Budget.objects.get()
        self.assertIsNone(budget.matter)
        self.assertEqual(budget.vat_amount, Decimal("0.00"))
        self.assertEqual(budget.total, Decimal("29.71"))

    def test_vat_rounds_half_cent_up_and_allows_free_lines(self):
        response = self.client.post(reverse("budgets:create"), self.data(**{
            "vat_rate": "5",
            "lines-0-quantity": "1",
            "lines-0-unit_price": "0.10",
            "lines-1-quantity": "1",
            "lines-1-unit_price": "0",
        }))
        self.assertEqual(response.status_code, 302)
        budget = Budget.objects.get()
        self.assertEqual(budget.subtotal, Decimal("0.10"))
        self.assertEqual(budget.vat_amount, Decimal("0.01"))
        self.assertEqual(budget.total, Decimal("0.11"))

    def test_rejects_mismatched_matter_and_invalid_inputs(self):
        for overrides in [
            {"matter": str(self.other_matter.pk)},
            {"vat_rate": "-1"},
            {"vat_rate": "101"},
            {"lines-0-quantity": "0"},
            {"lines-0-unit_price": "-1"},
            {"lines-0-unit_price": "1.001"},
        ]:
            response = self.client.post(reverse("budgets:create"), self.data(**overrides))
            self.assertEqual(response.status_code, 200, overrides)
            self.assertFalse(Budget.objects.exists(), overrides)
            self.assertFalse(BudgetLine.objects.exists(), overrides)

    def test_requires_at_least_one_line_and_limits_maximum(self):
        response = self.client.post(reverse("budgets:create"), self.data(
            **{"lines-0-DELETE": "on", "lines-1-DELETE": "on"}
        ))
        self.assertContains(response, "Añade al menos un concepto.")
        response = self.client.post(reverse("budgets:create"), self.data(**{"lines-TOTAL_FORMS": "51"}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Budget.objects.exists())

    def test_edit_all_states_lines_and_preserve_number(self):
        budget = self.create_budget()
        first, second = budget.lines.all()
        data = self.data(**{
            "status": Budget.Status.ACCEPTED,
            "vat_rate": "10",
            "lines-TOTAL_FORMS": "2",
            "lines-INITIAL_FORMS": "2",
            "lines-0-id": str(first.pk),
            "lines-0-description": "Consulta revisada",
            "lines-0-quantity": "1",
            "lines-0-unit_price": "100",
            "lines-1-id": str(second.pk),
            "lines-1-DELETE": "on",
        })
        self.client.force_login(self.other_user)
        response = self.client.post(reverse("budgets:edit", args=[budget.pk]), data)
        self.assertRedirects(response, reverse("budgets:detail", args=[budget.pk]))
        budget.refresh_from_db()
        self.assertEqual(budget.reference, "PRE-000001")
        self.assertEqual(budget.status, Budget.Status.ACCEPTED)
        self.assertEqual(budget.total, Decimal("110.00"))
        self.assertEqual(budget.lines.count(), 1)
        self.assertEqual(budget.updated_by, self.other_user)
        data.update(status=Budget.Status.REJECTED, **{"lines-0-unit_price": "120"})
        response = self.client.post(reverse("budgets:edit", args=[budget.pk]), data)
        self.assertRedirects(response, reverse("budgets:detail", args=[budget.pk]))
        budget.refresh_from_db()
        self.assertEqual(budget.total, Decimal("132.00"))

    def test_invalid_edit_is_atomic(self):
        budget = self.create_budget()
        first, second = budget.lines.all()
        data = self.data(**{
            "status": Budget.Status.SENT,
            "lines-INITIAL_FORMS": "2",
            "lines-0-id": str(first.pk),
            "lines-0-unit_price": "-5",
            "lines-1-id": str(second.pk),
        })
        self.assertEqual(self.client.post(reverse("budgets:edit", args=[budget.pk]), data).status_code, 200)
        budget.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(budget.status, Budget.Status.DRAFT)
        self.assertEqual(first.unit_price, Decimal("10.01"))

    def test_invalid_hidden_line_id_is_reported(self):
        budget = self.create_budget()
        first, _ = budget.lines.all()
        data = self.data(**{
            "lines-INITIAL_FORMS": "2",
            "lines-0-id": str(first.pk),
            "lines-1-id": "999999",
        })
        response = self.client.post(reverse("budgets:edit", args=[budget.pk]), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Escoja una opción válida")
        self.assertEqual(budget.lines.count(), 2)

    def test_shared_visibility_and_login_required(self):
        budget = self.create_budget()
        urls = [
            reverse("budgets:list"), reverse("budgets:create"),
            reverse("budgets:detail", args=[budget.pk]), reverse("budgets:edit", args=[budget.pk]),
            reverse("budgets:print", args=[budget.pk]),
        ]
        self.client.force_login(self.other_user)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(reverse("budgets:create"), self.data()).status_code, 302)

    def test_client_and_matter_pages_link_and_prefill(self):
        budget = self.create_budget()
        detail_url = reverse("budgets:detail", args=[budget.pk])
        self.assertContains(self.client.get(reverse("clients:detail", args=[self.customer.pk])), detail_url)
        self.assertContains(self.client.get(reverse("matters:detail", args=[self.matter.pk])), detail_url)
        self.assertNotContains(self.client.get(reverse("clients:detail", args=[self.other_customer.pk])), detail_url)
        response = self.client.get(reverse("budgets:create"), {"client": self.customer.pk, "matter": self.matter.pk})
        self.assertEqual(str(response.context["form"]["client"].value()), str(self.customer.pk))
        self.assertEqual(str(response.context["form"]["matter"].value()), str(self.matter.pk))

    def test_matter_choices_identify_their_client(self):
        html = str(BudgetForm()["matter"])
        self.assertIn('data-client-field="client"', html)
        self.assertIn(f'<option value="{self.matter.pk}" data-client-id="{self.customer.pk}"', html)
        self.assertIn(f'<option value="{self.other_matter.pk}" data-client-id="{self.other_customer.pk}"', html)
        self.assertContains(self.client.get(reverse("budgets:create")), "js/client_matter.js")
        budget = self.create_budget()
        response = self.client.get(reverse("budgets:edit", args=[budget.pk]))
        self.assertEqual(response.context["form"]["matter"].value(), self.matter.pk)
        self.assertContains(response, "js/client_matter.js")

    def test_cannot_change_client_of_matter_with_budget(self):
        self.create_budget()
        response = self.client.post(reverse("matters:edit", args=[self.matter.pk]), {
            "reference": self.matter.reference, "title": self.matter.title,
            "client": self.other_customer.pk, "status": self.matter.status, "description": "",
        })
        self.assertContains(response, "No se puede cambiar el cliente")
        self.matter.refresh_from_db()
        self.assertEqual(self.matter.client, self.customer)

    def test_post_requires_csrf(self):
        client = HttpClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse("budgets:create"), self.data()).status_code, 403)
