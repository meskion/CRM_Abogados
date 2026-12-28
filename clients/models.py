from django.conf import settings
from django.db import models

from accounts.soft_delete import SoftDeleteModel


class Client(SoftDeleteModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Activo"
        PROSPECT = "prospect", "Potencial"
        INACTIVE = "inactive", "Inactivo"

    full_name = models.CharField("nombre o razón social", max_length=180)
    email = models.EmailField("correo electrónico", blank=True)
    phone = models.CharField("teléfono", max_length=40, blank=True)
    status = models.CharField(
        "estado",
        max_length=12,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    notes = models.TextField("notas", blank=True)
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("última modificación", auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creado por",
        on_delete=models.PROTECT,
        related_name="created_clients",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="modificado por",
        on_delete=models.PROTECT,
        related_name="updated_clients",
    )

    class Meta:
        ordering = ["full_name"]
        verbose_name = "cliente"
        verbose_name_plural = "clientes"

    def __str__(self):
        return self.full_name
