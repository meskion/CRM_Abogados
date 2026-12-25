from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.shortcuts import render
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import QuestionForm, ReviewForm
from .services import AssistantError, SYSTEM_INSTRUCTION, generate_response, prepare_payload


REVIEW_SALT = "ai-assistant-review"


def session_identifier(request):
    if not request.session.session_key:
        request.session.create()
    return salted_hmac("ai-assistant-session", request.session.session_key).hexdigest()


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def assistant(request):
    context = {
        "session_id": session_identifier(request),
        "system_instruction": SYSTEM_INSTRUCTION,
        "enabled": bool(settings.GEMINI_API_KEY and settings.GEMINI_PAID_TERMS_CONFIRMED),
    }
    action = request.POST.get("action") if request.method == "POST" else None
    if action == "prepare":
        question_form = QuestionForm(request.POST)
        if question_form.is_valid():
            matter = question_form.cleaned_data["matter"]
            payload = prepare_payload(matter, question_form.cleaned_data["question"], question_form.cleaned_data["history"])
            if len(payload) <= 20000:
                token = signing.dumps({"user": request.user.pk, "matter": matter.pk}, salt=REVIEW_SALT)
                context["review_form"] = ReviewForm(initial={"matter": matter, "payload": payload, "review_token": token})
                context["selected_matter"] = matter
            else:
                question_form.add_error(None, "La conversación es demasiado larga. Inicia una nueva consulta.")
        context["question_form"] = question_form
    elif action == "send":
        review_form = ReviewForm(request.POST)
        if review_form.is_valid():
            matter = review_form.cleaned_data["matter"]
            payload = review_form.cleaned_data["payload"]
            try:
                token = signing.loads(review_form.cleaned_data["review_token"], salt=REVIEW_SALT, max_age=3600)
                if token != {"user": request.user.pk, "matter": matter.pk}:
                    raise signing.BadSignature
                answer = generate_response(payload)
            except signing.BadSignature:
                review_form.add_error(None, "La revisión ha caducado o no es válida. Prepara la consulta de nuevo.")
            except AssistantError as error:
                review_form.add_error(None, str(error))
            else:
                history = f"{payload}\n\nRespuesta generada:\n{answer}"
                context["question_form"] = QuestionForm(initial={"matter": matter, "history": history})
                context["selected_matter"] = matter
                context["new_history"] = True
        if "question_form" not in context:
            context["review_form"] = review_form
            context["selected_matter"] = review_form.cleaned_data.get("matter")
    else:
        context["question_form"] = QuestionForm(initial={"matter": request.GET.get("matter")})
    return render(request, "ai_assistant/home.html", context)
