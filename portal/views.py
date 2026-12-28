import logging
import uuid
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_POST

from clients.models import Client
from correspondence.services import MailError, send_message
from agenda.models import Event
from documents.file_access import open_document
from documents.models import Document
from matters.models import Matter

from .models import PORTAL_GROUP, PortalAccount


logger = logging.getLogger(__name__)


def portal_link(user):
    base = urlsplit(settings.PUBLIC_BASE_URL)
    if (
        base.scheme not in ({"http", "https"} if settings.DEBUG else {"https"})
        or not base.hostname or base.username or base.password
        or base.path not in ("", "/") or base.query or base.fragment
    ):
        raise MailError("La dirección pública de la aplicación no está configurada correctamente.")
    path = reverse("portal:password_confirm", kwargs={
        "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
    })
    return settings.PUBLIC_BASE_URL.rstrip("/") + path


def send_access_email(user, *, invitation):
    link = portal_link(user)
    subject = "Invitación al portal de LexVeltia" if invitation else "Recuperación de acceso a LexVeltia"
    body = (
        "Esta es una demostración con información ficticia.\n\n"
        f"Tu usuario es: {user.username}\n"
        f"Para establecer una contraseña, abre este enlace: {link}\n\n"
        "El enlace caduca en 24 horas. Si no esperabas este mensaje, ignóralo."
    )
    send_message(user.email, subject, body, idempotency_key=f"portal-access/{uuid.uuid4()}")


@login_required
def home(request):
    if not hasattr(request.user, "portal_account"):
        raise PermissionDenied
    client = request.user.portal_account.client
    matters = Matter.objects.filter(client=client).order_by("-updated_at", "reference")
    return render(request, "portal/home.html", {"portal_client": client, "matters": matters})


@login_required
def matter_detail(request, pk):
    if not hasattr(request.user, "portal_account"):
        raise PermissionDenied
    matter = Matter.objects.filter(pk=pk, client=request.user.portal_account.client).first()
    if matter is None:
        return redirect("portal:home")
    documents = Document.objects.filter(
        matter=matter, client=request.user.portal_account.client, visible_to_client=True,
    )
    return render(request, "portal/matter.html", {"matter": matter, "documents": documents})


@login_required
def document_download(request, pk):
    if not hasattr(request.user, "portal_account"):
        raise PermissionDenied
    client = request.user.portal_account.client
    document = get_object_or_404(
        Document, pk=pk, client=client, matter__client=client, visible_to_client=True,
    )
    try:
        source = open_document(document)
    except FileNotFoundError:
        messages.error(request, "El archivo ya no está disponible. Contacta con el despacho.")
        return redirect("portal:matter", pk=document.matter_id)
    except OSError as error:
        raise Http404("No se pudo abrir el documento.") from error
    response = FileResponse(source, as_attachment=True, filename=document.original_filename)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def calendar(request):
    if not hasattr(request.user, "portal_account"):
        raise PermissionDenied
    events = Event.objects.filter(
        matter__client=request.user.portal_account.client,
        kind=Event.Kind.APPOINTMENT, visible_to_client=True,
    ).select_related("matter").order_by("starts_at", "pk")
    return render(request, "portal/calendar.html", {"events": events})


@login_required
@require_POST
def invite(request, client_id):
    try:
        with transaction.atomic():
            client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
            address = client.email.strip().casefold()
            validate_email(address)
            if len(address) > 150:
                raise MailError("La dirección de correo es demasiado larga para el nombre de usuario.")
            account = PortalAccount.objects.select_related("user").filter(client=client).first()
            if account is None:
                if get_user_model().objects.filter(username__iexact=address).exists():
                    raise MailError("Ya existe una cuenta con ese nombre de usuario.")
                user = get_user_model().objects.create_user(username=address, email=address)
                user.set_unusable_password()
                user.save(update_fields=["password"])
                user.groups.add(Group.objects.get_or_create(name=PORTAL_GROUP)[0])
                account = PortalAccount.objects.create(user=user, client=client, email=address)
            elif not account.user.is_active:
                raise MailError("La cuenta del portal está desactivada.")
            elif not account.user.has_usable_password() and account.email != address:
                if get_user_model().objects.filter(username__iexact=address).exclude(pk=account.user_id).exists():
                    raise MailError("Ya existe una cuenta con ese nombre de usuario.")
                account.user.username = address
                account.user.email = address
                account.user.save(update_fields=["username", "email"])
                account.email = address
                account.save(update_fields=["email"])
        if account.user.has_usable_password():
            raise MailError("El cliente ya ha activado su cuenta. Puede utilizar la recuperación de acceso.")
        if not account.user.is_active:
            raise MailError("La cuenta del portal está desactivada.")
        send_access_email(account.user, invitation=True)
    except ValidationError:
        messages.error(request, "El cliente necesita una dirección de correo válida.")
    except IntegrityError:
        messages.error(request, "Ya existe una cuenta del portal con esa dirección de correo.")
    except MailError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "El proveedor ha aceptado la invitación; la entrega no está confirmada.")
    return redirect("clients:detail", pk=client_id)


@login_required
@require_POST
def toggle_access(request, client_id):
    if not request.user.is_staff:
        raise PermissionDenied
    with transaction.atomic():
        get_object_or_404(Client.objects.select_for_update(), pk=client_id)
        account = get_object_or_404(
            PortalAccount.objects.select_for_update().select_related("user"), client_id=client_id
        )
        user = account.user
        if user.is_staff or user.is_superuser:
            raise PermissionDenied
        if user.is_active:
            user.is_active = False
            user.set_unusable_password()
            user.save(update_fields=["is_active", "password"])
            messages.success(request, "El acceso se ha desactivado y sus enlaces anteriores han dejado de ser válidos.")
        else:
            user.is_active = True
            user.save(update_fields=["is_active"])
            messages.success(request, "El acceso se ha reactivado. Envía una nueva invitación.")
    return redirect("clients:detail", pk=client_id)


class ResetRequestForm(forms.Form):
    email = forms.EmailField(label="Correo electrónico")


def password_reset(request):
    form = ResetRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        account = PortalAccount.objects.select_related("user").filter(
            email=form.cleaned_data["email"].casefold(), user__is_active=True,
            client__deleted_at__isnull=True,
        ).first()
        if account:
            try:
                send_access_email(account.user, invitation=not account.user.has_usable_password())
            except MailError as error:
                logger.warning("No se pudo enviar un correo de recuperación: %s", error)
        return redirect("portal:password_reset_done")
    return render(request, "portal/password_reset.html", {"form": form})


def password_reset_done(request):
    return render(request, "portal/password_reset_done.html")


class PortalPasswordConfirmView(PasswordResetConfirmView):
    template_name = "portal/password_confirm.html"
    success_url = reverse_lazy("portal:password_complete")

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user and user.is_active and hasattr(user, "portal_account"):
            return user
        return None


def password_complete(request):
    return render(request, "portal/password_complete.html")
