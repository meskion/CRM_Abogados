import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import transaction

from correspondence.forms import OutboundEmailForm
from correspondence.models import EmailRecord
from correspondence.services import MailError, send_message
from clients.models import Client
from matters.models import Matter

from .models import ToolAction


EMAIL_DRAFT_SALT = "ai-assistant-email-draft"
EMAIL_DRAFT_MAX_AGE = 4 * 60 * 60


def prepare_email(user_id, matter_id, request_id, subject, body):
    from .mcp_tools import clean_value, scoped

    user, matter = scoped(user_id, matter_id)
    subject = subject.replace("{{cliente}}", matter.client.full_name)
    body = body.replace("{{cliente}}", matter.client.full_name)
    form = OutboundEmailForm({
        "client": matter.client_id, "matter": matter.pk, "subject": subject, "body": body,
    })
    if not form.is_valid():
        return {"error": clean_value(form.errors.get_json_data(), matter)}
    data = {
        "user": user.pk, "matter": matter.pk, "client": matter.client_id,
        "recipient": matter.client.email, "subject": form.cleaned_data["subject"],
        "body": form.cleaned_data["body"], "request_id": str(request_id),
    }
    return {
        "action": "correo preparado",
        "draft": {
            "recipient": data["recipient"], "subject": data["subject"], "body": data["body"],
            "token": signing.dumps(data, salt=EMAIL_DRAFT_SALT, compress=True),
        },
    }


def send_confirmed_email(user, matter_id, token, preview):
    from .mcp_tools import action_fingerprint

    try:
        data = signing.loads(token, salt=EMAIL_DRAFT_SALT, max_age=EMAIL_DRAFT_MAX_AGE)
        if not isinstance(data, dict) or data["user"] != user.pk or data["matter"] != matter_id:
            raise ValueError
        request_id = uuid.UUID(data["request_id"])
        recipient, subject, body = data["recipient"], data["subject"], data["body"]
        if not all(isinstance(value, str) for value in (recipient, subject, body)):
            raise ValueError
        if preview != {"recipient": recipient, "subject": subject, "body": body}:
            raise ValueError
        client_id = int(data["client"])
    except (signing.BadSignature, KeyError, ValueError, TypeError, AttributeError):
        return {"error": "El borrador no es válido o ha caducado. Prepara otro correo."}

    fingerprint = action_fingerprint("email", matter_id, client_id, {
        "recipient": recipient, "subject": subject, "body": body,
    })
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk, is_active=True)
        receipt = ToolAction.objects.filter(user=user, request_id=request_id, fingerprint=fingerprint).first()
        if receipt:
            return {"action": receipt.action, "id": receipt.object_id}
        matter = Matter.objects.select_for_update().select_related("client").filter(pk=matter_id).first()
        client = Client.objects.select_for_update().filter(pk=client_id).first()
        if not matter or not client or matter.client_id != client_id or client.email != recipient:
            return {"error": "El cliente o su correo han cambiado. Prepara otro borrador antes de enviar."}
        form = OutboundEmailForm({"client": client_id, "matter": matter_id, "subject": subject, "body": body})
        if not form.is_valid():
            return {"error": "El borrador ya no es válido. Prepara otro correo."}
        try:
            provider_id = send_message(
                recipient, subject, body,
                idempotency_key=f"assistant/{user.pk}/{request_id}/{fingerprint}",
            )
        except MailError as error:
            return {"error": str(error)}
        record, created = EmailRecord.objects.get_or_create(
            provider_id=provider_id,
            defaults={
                "direction": EmailRecord.Direction.OUTBOUND, "sender": settings.RESEND_FROM_EMAIL,
                "recipient": recipient, "subject": subject, "body": body,
                "client": client, "matter": matter, "sent_by": user,
            },
        )
        if not created and (
            record.direction != EmailRecord.Direction.OUTBOUND or record.sent_by_id != user.pk
            or record.matter_id != matter.pk or record.recipient != recipient
            or record.subject != subject or record.body != body
        ):
            raise ValueError("El identificador del proveedor pertenece a otro correo.")
        ToolAction.objects.create(
            user=user, request_id=request_id, fingerprint=fingerprint,
            action="correo aceptado por el proveedor", object_id=record.pk,
        )
    return {"action": "correo aceptado por el proveedor", "id": record.pk}
