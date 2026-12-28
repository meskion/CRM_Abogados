from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import override

from agenda.services import alerts_for_user, deadline_warnings
from clients.models import Client
from documents.models import Document
from matters.models import Matter
from portal.models import PORTAL_GROUP, is_portal_user

from .forms import UserManagementForm


class DemoLoginView(LoginView):
    template_name = "accounts/login.html"

    def get_success_url(self):
        if is_portal_user(self.request.user):
            return reverse("portal:home")
        return super().get_success_url()


def admin_required(view):
    def check_admin(user):
        if not user.is_staff:
            raise PermissionDenied
        return True

    return login_required(user_passes_test(check_admin)(view))


@login_required
def dashboard(request):
    alert_tasks, alert_events = alerts_for_user(request.user)
    context = {
        "client_count": Client.objects.count(),
        "matter_count": Matter.objects.count(),
        "document_count": Document.objects.count(),
        "recent_matters": Matter.objects.select_related("client").order_by("-updated_at")[:5],
        "active_client_count": Client.objects.filter(status=Client.Status.ACTIVE).count(),
        "alert_tasks": alert_tasks,
        "alert_events": alert_events,
        "deadline_warnings": deadline_warnings(request.user),
    }
    return render(request, "accounts/dashboard.html", context)


@admin_required
@override("es")
def user_list(request):
    users = get_user_model().objects.filter(portal_account__isnull=True, deletion__isnull=True).exclude(groups__name=PORTAL_GROUP).order_by("username")
    return render(request, "accounts/user_list.html", {"managed_users": users})


@admin_required
@override("es")
def user_form(request, pk=None):
    user_model = get_user_model()
    if request.method == "POST":
        with transaction.atomic():
            active_admins = list(
                user_model.objects.select_for_update()
                .filter(is_staff=True, is_active=True)
                .order_by("pk")
            )
            if not any(admin.pk == request.user.pk for admin in active_admins):
                raise PermissionDenied
            managed_user = get_object_or_404(user_model.objects.select_for_update(of=("self",)), pk=pk, deletion__isnull=True) if pk else None
            if managed_user and is_portal_user(managed_user):
                raise Http404
            if managed_user and managed_user.is_superuser:
                raise PermissionDenied
            was_active_admin = managed_user and managed_user.is_active and managed_user.is_staff
            form = UserManagementForm(request.POST, instance=managed_user)
            if form.is_valid():
                will_be_active_admin = form.cleaned_data["is_active"] and form.cleaned_data["role"] == form.Role.ADMIN
                if was_active_admin and not will_be_active_admin and len(active_admins) == 1:
                    form.add_error(None, "Debe quedar al menos un administrador activo.")
                else:
                    saved_user = form.save()
                    if saved_user.pk == request.user.pk and form.cleaned_data.get("password1"):
                        update_session_auth_hash(request, saved_user)
                    messages.success(request, "El usuario se ha guardado.")
                    if saved_user.pk == request.user.pk and not will_be_active_admin:
                        return redirect("dashboard")
                    return redirect("accounts:user_list")
    else:
        managed_user = get_object_or_404(user_model.objects.filter(portal_account__isnull=True, deletion__isnull=True).exclude(groups__name=PORTAL_GROUP), pk=pk) if pk else None
        if managed_user and managed_user.is_superuser:
            raise PermissionDenied
        form = UserManagementForm(instance=managed_user)
    return render(request, "accounts/user_form.html", {"form": form, "managed_user": managed_user})


def health_check(request):
    return HttpResponse("ok", content_type="text/plain")
