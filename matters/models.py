from django.conf import settings
from django.db import models

from accounts.soft_delete import SoftDeleteModel
from clients.models import Client


class MatterNumberSequence(models.Model):
    year = models.PositiveSmallIntegerField(primary_key=True)
    last_number = models.PositiveBigIntegerField(default=0)


class Matter(SoftDeleteModel):
    deleted_parents = ("client",)
    class Status(models.TextChoices):
        OPEN = "open", "Abierto"
        IN_PROGRESS = "in_progress", "En curso"
        CLOSED = "closed", "Cerrado"

    reference = models.CharField("número de expediente", max_length=40, unique=True)
    title = models.CharField("asunto", max_length=180)
    client = models.ForeignKey(
        Client,
        verbose_name="cliente",
        on_delete=models.PROTECT,
        related_name="matters",
    )
    description = models.TextField("descripción", blank=True)
    status = models.CharField(
        "estado",
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("última modificación", auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creado por",
        on_delete=models.PROTECT,
        related_name="created_matters",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="modificado por",
        on_delete=models.PROTECT,
        related_name="updated_matters",
    )

    class Meta:
        ordering = ["-updated_at", "reference"]
        verbose_name = "expediente"
        verbose_name_plural = "expedientes"

    def __str__(self):
        return f"{self.reference} · {self.title}"
