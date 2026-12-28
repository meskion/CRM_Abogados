from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from accounts.soft_delete import SoftDeleteModel

CENT = Decimal("0.01")


def round_money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class Budget(SoftDeleteModel):
    deleted_parents = ("client", "matter", "matter__client")
    class Status(models.TextChoices):
        DRAFT = "draft", "Borrador"
        SENT = "sent", "Enviado"
        ACCEPTED = "accepted", "Aceptado"
        REJECTED = "rejected", "Rechazado"

    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="budgets", verbose_name="cliente")
    matter = models.ForeignKey("matters.Matter", on_delete=models.PROTECT, related_name="budgets", verbose_name="expediente", null=True, blank=True)
    date = models.DateField("fecha", default=timezone.localdate)
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.DRAFT)
    vat_rate = models.DecimalField("IVA (%)", max_digits=5, decimal_places=2, default=Decimal("21.00"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))])
    notes = models.TextField("observaciones", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_budgets")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_budgets")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pk"]
        verbose_name = "presupuesto"
        verbose_name_plural = "presupuestos"

    def clean(self):
        super().clean()
        if self.client_id and self.matter_id and self.matter.client_id != self.client_id:
            raise ValidationError({"matter": "El expediente no corresponde al cliente seleccionado."})

    @property
    def reference(self):
        return f"PRE-{self.pk:06d}"

    @property
    def subtotal(self):
        return sum((line.amount for line in self.lines.all()), Decimal("0.00"))

    @property
    def vat_amount(self):
        return round_money(self.subtotal * self.vat_rate / Decimal("100"))

    @property
    def total(self):
        return self.subtotal + self.vat_amount

    def __str__(self):
        return self.reference


class BudgetLine(models.Model):
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField("concepto", max_length=200)
    quantity = models.DecimalField("cantidad", max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    unit_price = models.DecimalField("precio unitario (€)", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])

    class Meta:
        ordering = ["pk"]
        verbose_name = "línea de presupuesto"
        verbose_name_plural = "líneas de presupuesto"

    @property
    def amount(self):
        return round_money(self.quantity * self.unit_price)
