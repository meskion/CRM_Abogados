import json
import logging
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseServerError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from svix.webhooks import Webhook, WebhookVerificationError

from matters.models import Matter

from .forms import EmailAssociationForm, OutboundEmailForm
from .models import EmailRecord
from .services import MailError, forward_inbound, inbound_text, retrieve_inbound, send_message


logger = logging.getLogger(__name__)


@login_required
def email_list(request):
    emails = EmailRecord.objects.select_related("client", "matter", "sent_by")
    return render(request, "correspondence/list.html", {"emails": emails})


@login_required
def email_compose(request):
    form = OutboundEmailForm(request.POST or None, initial={
        "client": request.GET.get("client"),
        "matter": request.GET.get("matter"),
    })
    if request.method == "POST" and form.is_valid():
        client = form.cleaned_data["client"]
        try:
            provider_id = send_message(
                client.email,
                form.cleaned_data["subject"],
                form.cleaned_data["body"],
                idempotency_key=f"manual/{uuid.uuid4()}",
            )
        except MailError as error:
            form.add_error(None, str(error))
        else:
            with transaction.atomic():
                matter = form.cleaned_data["matter"]
                changed_matter = False
                if matter:
                    matter = get_object_or_404(Matter.objects.select_for_update(), pk=matter.pk)
                    if matter.client_id != client.pk:
                        matter = None
                        changed_matter = True
                record = EmailRecord.objects.create(
                    direction=EmailRecord.Direction.OUTBOUND,
                    provider_id=provider_id,
                    sender=settings.RESEND_FROM_EMAIL,
                    recipient=client.email,
                    subject=form.cleaned_data["subject"],
                    body=form.cleaned_data["body"],
                    client=client,
                    matter=matter,
                    sent_by=request.user,
                )
            if changed_matter:
                messages.warning(request, "Correo aceptado, pero no se ha vinculado al expediente porque cambió de cliente.")
            else:
                messages.success(request, "El proveedor ha aceptado el correo; la entrega no está confirmada.")
            return redirect("correspondence:detail", pk=record.pk)
    return render(request, "correspondence/compose.html", {"form": form})


@login_required
def email_detail(request, pk):
    email = get_object_or_404(EmailRecord.objects.select_related("client", "matter", "sent_by"), pk=pk)
    if email.direction == EmailRecord.Direction.INBOUND:
        form = EmailAssociationForm(request.POST or None, initial={"client": email.client, "matter": email.matter})
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                matter = form.cleaned_data["matter"]
                client = form.cleaned_data["client"]
                if matter:
                    matter = get_object_or_404(Matter.objects.select_for_update(), pk=matter.pk)
                    if matter.client_id != client.pk:
                        form.add_error("matter", "El expediente ya no corresponde al cliente seleccionado.")
                if not form.errors:
                    email.client = client
                    email.matter = matter
                    email.save(update_fields=["client", "matter"])
                    messages.success(request, "La asociación se ha guardado.")
                    return redirect("correspondence:detail", pk=email.pk)
    else:
        form = None
    return render(request, "correspondence/detail.html", {"email": email, "form": form})


@login_required
@require_POST
def retry_forward(request, pk):
    email = get_object_or_404(EmailRecord, pk=pk, direction=EmailRecord.Direction.INBOUND)
    try:
        forward_inbound(email)
    except MailError as error:
        messages.error(request, str(error))
    else:
        if settings.MAIL_FORWARD_TO:
            messages.success(request, "El proveedor ha aceptado el reenvío; la entrega no está confirmada.")
        else:
            messages.error(request, "El buzón de reenvío no está configurado.")
    return redirect("correspondence:detail", pk=email.pk)


@csrf_exempt
@require_POST
def resend_webhook(request):
    if not settings.RESEND_WEBHOOK_SECRET:
        return HttpResponse("Webhook no configurado.", status=503)
    try:
        event = Webhook(settings.RESEND_WEBHOOK_SECRET).verify(request.body, dict(request.headers))
    except WebhookVerificationError:
        return HttpResponseBadRequest("Firma no válida.")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return HttpResponseBadRequest("Evento no válido.")
    try:
        if not isinstance(event, dict):
            return HttpResponseBadRequest("Evento no válido.")
        if event["type"] != "email.received":
            return HttpResponse(status=200)
        raw_id = event["data"]["email_id"]
        if not isinstance(raw_id, str):
            return HttpResponseBadRequest("Evento no válido.")
        email_id = str(uuid.UUID(raw_id))
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("Evento no válido.")

    record = EmailRecord.all_objects.filter(provider_id=email_id, direction=EmailRecord.Direction.INBOUND).first()
    if record is not None and not EmailRecord.objects.filter(pk=record.pk).exists():
        return HttpResponse(status=200)
    if record is None:
        try:
            received = retrieve_inbound(email_id)
        except MailError:
            return HttpResponse("No se pudo recuperar el correo.", status=503)
        recipients = received.get("to") or []
        body, body_truncated, body_converted = inbound_text(received)
        record, _ = EmailRecord.objects.get_or_create(
            provider_id=email_id,
            defaults={
                "direction": EmailRecord.Direction.INBOUND,
                "sender": (received.get("from") or "")[:320],
                "recipient": ", ".join(recipients)[:320],
                "subject": (received.get("subject") or "(Sin asunto)").replace("\n", " ").replace("\r", " ")[:255],
                "body": body,
                "body_truncated": body_truncated,
                "body_converted": body_converted,
                "forward_status": (
                    EmailRecord.ForwardStatus.PENDING if settings.MAIL_FORWARD_TO
                    else EmailRecord.ForwardStatus.DISABLED
                ),
            },
        )
    if record.direction != EmailRecord.Direction.INBOUND:
        logger.error("El identificador recibido ya pertenece a un correo saliente.")
        return HttpResponseServerError("Conflicto de identificador.")
    if record.forward_status in (EmailRecord.ForwardStatus.PENDING, EmailRecord.ForwardStatus.FAILED):
        try:
            forward_inbound(record)
        except MailError:
            logger.warning("El reenvío del correo recibido requiere revisión.")
    return HttpResponse(status=200)
