from django.conf import settings
from django.utils.crypto import salted_hmac


def assistant_context(request):
    session_key = request.session.session_key if request.user.is_authenticated else None
    return {
        "assistant_session_id": salted_hmac("ai-assistant-session", session_key).hexdigest() if session_key else "",
        "assistant_enabled": bool(settings.GEMINI_API_KEY and settings.GEMINI_PAID_TERMS_CONFIRMED),
    }
