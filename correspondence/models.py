from django.conf import settings
from django.db import models

from accounts.soft_delete import SoftDeleteModel


class EmailRecord(SoftDeleteModel):
    deleted_parents = ("client", "matter", "matter__client")
    class Direction(models.TextChoices):
        INBOUND = "inbound", "Recibido"
        OUTBOUND = "outbound", "Enviado"

    class ForwardStatus(models.TextChoices):
        DISABLED = "disabled", "No configurado"
        PENDING = "pending", "Pendiente"
        ACCEPTED = "accepted", "Aceptado"
        FAILED = "failed", "Fallido"

    direction = models.CharField(max_length=8, choices=Direction.choices)
    provider_id = models.CharField(max_length=100, unique=True)
    sender = models.CharField("remitente", max_length=320)
    recipient = models.CharField("destinatario", max_length=320)
    subject = models.CharField("asunto", max_length=255)
    body = models.TextField("mensaje")
    body_truncated = models.BooleanField(default=False)
    body_converted = models.BooleanField(default=False)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.PROTECT)
    matter = models.ForeignKey("matters.Matter", null=True, blank=True, on_delete=models.PROTECT)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    received_at = models.DateTimeField(auto_now_add=True)
    forward_status = models.CharField(max_length=10, choices=ForwardStatus.choices, default=ForwardStatus.DISABLED)

    class Meta:
        ordering = ["-received_at", "-pk"]


class MailRateLimit(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    last_attempt = models.DateTimeField(null=True)
