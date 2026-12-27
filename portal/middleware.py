from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .models import is_portal_user


class PortalIsolationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.user.is_authenticated and is_portal_user(request.user):
            match = request.resolver_match
            if match.view_name not in {"portal:home", "portal:matter", "portal:document_download", "portal:calendar", "logout"}:
                if hasattr(request.user, "portal_account"):
                    return redirect("portal:home")
                raise PermissionDenied
