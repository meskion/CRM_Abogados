import json
import logging
import uuid

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import JsonResponse
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from matters.models import Matter
from portal.models import is_portal_user

from .services import ChatError, anonymize, chat
from .email_tools import send_confirmed_email


HISTORY_SALT = "ai-assistant-chat-history"
logger = logging.getLogger(__name__)


@login_required
def assistant(request):
    return redirect("dashboard")


@never_cache
@login_required
@require_GET
def matters(request):
    if is_portal_user(request.user):
        return JsonResponse({"error": "Acceso no autorizado."}, status=403)
    entries = Matter.objects.order_by("reference").values("id", "reference", "title")
    return JsonResponse({"matters": list(entries)})


@never_cache
@login_required
@require_POST
def message(request):
    if is_portal_user(request.user):
        return JsonResponse({"error": "Acceso no autorizado."}, status=403)
    try:
        if len(request.body) > 40000:
            raise ValueError
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
        matter_id = int(data["matter"])
        request_id = uuid.UUID(data["request_id"])
        question = data["question"]
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise ValueError
        token = data.get("history", "")
        if not isinstance(token, str) or len(token) > 30000:
            raise ValueError
        history_data = signing.loads(token, salt=HISTORY_SALT, max_age=4 * 60 * 60) if token else None
        if history_data and (history_data.get("user") != request.user.pk or history_data.get("matter") != matter_id):
            raise ValueError
        history = history_data["messages"] if history_data else []
    except (ValueError, KeyError, TypeError, signing.BadSignature, AttributeError):
        return JsonResponse({"error": "La consulta o el historial no son válidos. Inicia una nueva conversación."}, status=400)

    matter = Matter.objects.select_related("client").filter(pk=matter_id).first()
    if matter is None:
        return JsonResponse({"error": "El expediente seleccionado no existe."}, status=404)
    try:
        result = chat(request.user.pk, matter, request_id, question, history)
    except ChatError as error:
        return JsonResponse({"error": str(error), "actions": error.actions}, status=503)
    history.extend([
        {"role": "user", "text": anonymize(question, matter)},
        {"role": "model", "text": result["answer"]},
    ])
    while len(history) > 12 or sum(len(item["text"]) for item in history) > 16000:
        history = history[2:]
    result["history"] = signing.dumps(
        {"user": request.user.pk, "matter": matter_id, "messages": history},
        salt=HISTORY_SALT, compress=True,
    )
    return JsonResponse(result)


@never_cache
@login_required
@require_POST
def confirm_email(request):
    if is_portal_user(request.user):
        return JsonResponse({"error": "Acceso no autorizado."}, status=403)
    try:
        if len(request.body) > 400000:
            raise ValueError
        data = json.loads(request.body)
        matter_id = int(data["matter"])
        token = data["token"]
        preview = data["preview"]
        if not isinstance(token, str) or not token or len(token) > 300000:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "El borrador no es válido."}, status=400)
    try:
        result = send_confirmed_email(request.user, matter_id, token, preview)
    except Exception as error:
        logger.error("No se pudo confirmar el envío del correo: %s", type(error).__name__)
        return JsonResponse({
            "error": "No se pudo confirmar el envío. Revisa los correos registrados antes de reintentar este mismo borrador."
        }, status=503)
    return JsonResponse(result, status=400 if "error" in result else 200)
