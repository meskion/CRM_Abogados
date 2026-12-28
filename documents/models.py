import uuid
from pathlib import Path

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models

from accounts.soft_delete import SoftDeleteModel
from clients.models import Client
from matters.models import Matter

from .validators import ALLOWED_EXTENSIONS, validate_document_file


def document_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"documents/{uuid.uuid4().hex}{extension}"


class Document(SoftDeleteModel):
    deleted_parents = ("client", "matter", "matter__client")
    client = models.ForeignKey(
        Client,
        verbose_name="cliente",
        on_delete=models.PROTECT,
        related_name="documents",
    )
    matter = models.ForeignKey(
        Matter,
        verbose_name="expediente",
        on_delete=models.PROTECT,
        related_name="documents",
        blank=True,
        null=True,
    )
    title = models.CharField("nombre del documento", max_length=180)
    original_filename = models.CharField("nombre original", max_length=255)
    file = models.FileField(
        "archivo",
        upload_to=document_upload_path,
        validators=[
            FileExtensionValidator(
                allowed_extensions=[extension.lstrip(".") for extension in ALLOWED_EXTENSIONS]
            ),
            validate_document_file,
        ],
    )
    notes = models.CharField("notas", max_length=240, blank=True)
    visible_to_client = models.BooleanField(
        "visible para el cliente", default=False,
        help_text="El cliente podrá descargar el archivo desde el portal. Requiere un expediente.",
    )
    uploaded_at = models.DateTimeField("subido", auto_now_add=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="subido por",
        on_delete=models.PROTECT,
        related_name="uploaded_documents",
    )

    class Meta:
        ordering = ["-uploaded_at"]
        verbose_name = "documento"
        verbose_name_plural = "documentos"

    def clean(self):
        super().clean()
        if self.matter_id and self.client_id and self.matter.client_id != self.client_id:
            from django.core.exceptions import ValidationError

            raise ValidationError(
                {"matter": "El expediente seleccionado no pertenece al cliente indicado."}
            )
        if self.visible_to_client and not self.matter_id:
            from django.core.exceptions import ValidationError

            raise ValidationError({"visible_to_client": "Selecciona un expediente para compartir el documento."})

    def __str__(self):
        return self.title
