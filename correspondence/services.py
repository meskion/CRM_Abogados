import logging
from datetime import timedelta
from html import unescape

import resend
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.utils import timezone
from django.utils.html import strip_tags
from resend.exceptions import ResendError

from .models import EmailRecord, MailRateLimit


logger = logging.getLogger(__name__)
MAX_BODY_LENGTH = 20000


class MailError(Exception):
    pass


def send_message(recipient, subject, body, *, idempotency_key):
    recipient = recipient.strip()
    try:
        validate_email(recipient)
    except ValidationError as error:
        raise MailError("La dirección de destino no es válida.") from error
    if recipient.casefold() not in settings.MAIL_ALLOWED_RECIPIENTS:
        raise MailError("La dirección de destino no está autorizada para esta demo.")
    if not settings.MAIL_ENABLED or not settings.RESEND_API_KEY or not settings.RESEND_FROM_EMAIL:
        raise MailError("El envío de correo no está configurado o está desactivado.")

    MailRateLimit.objects.get_or_create(pk=1)
    now = timezone.now()
    cutoff = now - timedelta(seconds=settings.MAIL_MIN_INTERVAL_SECONDS)
    reserved = MailRateLimit.objects.filter(pk=1).filter(
        Q(last_attempt__isnull=True) | Q(last_attempt__lte=cutoff)
    ).update(last_attempt=now)
    if not reserved:
        raise MailError("Espera unos segundos antes de enviar otro correo.")

    resend.api_key = settings.RESEND_API_KEY
    params = {
        "from": settings.RESEND_FROM_EMAIL,
        "to": [recipient],
        "subject": subject,
        "text": body,
    }
    if settings.RESEND_REPLY_TO:
        params["reply_to"] = settings.RESEND_REPLY_TO
    try:
        response = resend.Emails.send(params, {"idempotency_key": idempotency_key})
    except ResendError as error:
        logger.warning("Resend no ha aceptado un correo: %s", error.error_type)
        raise MailError("El proveedor no ha aceptado el correo. Revisa la configuración y vuelve a intentarlo.") from error
    if not response.get("id"):
        logger.error("Resend devolvió una respuesta de envío sin identificador.")
        raise MailError("El proveedor no ha confirmado el envío.")
    return response["id"]


def retrieve_inbound(email_id):
    if not settings.RESEND_API_KEY:
        raise MailError("La recepción de correo no está configurada.")
    resend.api_key = settings.RESEND_API_KEY
    try:
        return resend.Emails.Receiving.get(email_id, {"html_format": "cid"})
    except ResendError as error:
        logger.warning("No se pudo recuperar el correo recibido: %s", error.error_type)
        raise MailError("No se pudo recuperar el correo recibido.") from error


def inbound_text(email):
    text = email.get("text")
    converted = text is None
    html = email.get("html") or ""
    if converted:
        text = unescape(strip_tags(html[:100000]))
    truncated = len(text) > MAX_BODY_LENGTH or (converted and len(html) > 100000)
    return text[:MAX_BODY_LENGTH], truncated, converted


def forward_inbound(record):
    if record.forward_status == EmailRecord.ForwardStatus.ACCEPTED:
        return
    if not settings.MAIL_FORWARD_TO:
        record.forward_status = EmailRecord.ForwardStatus.DISABLED
        record.save(update_fields=["forward_status"])
        return
    body = (
        f"Remitente: {record.sender}\n"
        f"Destinatario: {record.recipient}\n"
        f"Asunto: {record.subject}\n\n"
        f"{record.body}\n\n"
        f"{'El texto se ha recortado para la demo. ' if record.body_truncated else ''}"
        "Reenvío de demostración: no se incluyen adjuntos."
    )
    try:
        send_message(
            settings.MAIL_FORWARD_TO,
            f"Reenvío: {record.subject}"[:255],
            body,
            idempotency_key=f"inbound-forward/{record.provider_id}",
        )
    except MailError:
        EmailRecord.objects.filter(pk=record.pk).exclude(
            forward_status=EmailRecord.ForwardStatus.ACCEPTED
        ).update(forward_status=EmailRecord.ForwardStatus.FAILED)
        raise
    EmailRecord.objects.filter(pk=record.pk).update(forward_status=EmailRecord.ForwardStatus.ACCEPTED)
