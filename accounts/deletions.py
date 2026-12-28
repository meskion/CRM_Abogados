from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from agenda.models import CalculatedDeadline, Event, SimulatedNotice, Task
from budgets.models import Budget, BudgetLine
from clients.models import Client
from correspondence.models import EmailRecord
from documents.models import Document
from matters.models import Matter
from portal.models import PORTAL_GROUP, PortalAccount, is_portal_user

from .models import DeletedUser
from .views import admin_required


TYPES = {
    "client": (Client, "cliente", "clients:list"),
    "matter": (Matter, "expediente", "matters:list"),
    "document": (Document, "documento", "documents:list"),
    "task": (Task, "tarea", "agenda:tasks"),
    "event": (Event, "evento", "agenda:calendar"),
    "budget": (Budget, "presupuesto", "budgets:list"),
    "email": (EmailRecord, "correo", "correspondence:list"),
    "user": (None, "usuario", "accounts:user_list"),
}


@admin_required
def event_list(request):
    events = Event.objects.select_related("assignee", "matter").order_by("starts_at", "pk")
    return render(request, "accounts/delete_events.html", {"events": events})


def locked(queryset):
    return list(queryset.select_for_update(of=("self",)).order_by("pk"))


def display(obj):
    if isinstance(obj, EmailRecord):
        return obj.subject
    if isinstance(obj, BudgetLine):
        return obj.description
    if isinstance(obj, CalculatedDeadline):
        return f"Plazo calculado de {obj.event.title}"
    if isinstance(obj, SimulatedNotice):
        return f"Aviso simulado #{obj.pk}"
    if isinstance(obj, PortalAccount):
        return f"Cuenta del portal: {obj.email}"
    return str(obj)


def row(obj, label=None):
    return {
        "type": obj._meta.label_lower,
        "id": obj.pk,
        "label": label or str(obj._meta.verbose_name),
        "name": display(obj),
    }


def deletion_plan(kind, target):
    groups = {type(target): [target]}
    portal_accounts = []
    assignments = []
    if kind == "client":
        groups[Matter] = locked(Matter.objects.filter(client=target))
        groups[Document] = locked(Document.objects.filter(Q(client=target) | Q(matter__client=target)))
        groups[Budget] = locked(Budget.objects.filter(Q(client=target) | Q(matter__client=target)))
        groups[EmailRecord] = locked(EmailRecord.objects.filter(Q(client=target) | Q(matter__client=target)))
        groups[Task] = locked(Task.objects.filter(matter__client=target))
        groups[Event] = locked(Event.objects.filter(matter__client=target))
        portal_accounts = locked(PortalAccount.objects.filter(client=target))
    elif kind == "matter":
        groups[Document] = locked(Document.objects.filter(matter=target))
        groups[Budget] = locked(Budget.objects.filter(matter=target))
        groups[EmailRecord] = locked(EmailRecord.objects.filter(matter=target))
        groups[Task] = locked(Task.objects.filter(matter=target))
        groups[Event] = locked(Event.objects.filter(matter=target))
    elif kind == "user":
        assignments = locked(Task.objects.filter(assignee=target)) + locked(Event.objects.filter(assignee=target))

    for account in portal_accounts:
        account.user = get_object_or_404(get_user_model().objects.select_for_update(), pk=account.user_id)
        if account.user.is_staff or account.user.is_superuser:
            raise PermissionDenied("No se puede borrar una cuenta de administrador.")

    budgets = groups.get(Budget, [])
    tasks = groups.get(Task, [])
    events = groups.get(Event, [])
    lines = locked(BudgetLine.objects.filter(budget__in=budgets))
    deadlines = locked(CalculatedDeadline.objects.select_related("event").filter(event__in=events))
    notices = locked(SimulatedNotice.objects.filter(Q(task__in=tasks) | Q(event__in=events)))
    rows = [row(obj) for objects in groups.values() for obj in objects]
    rows += [row(account, "acceso al portal") for account in portal_accounts]
    rows += [row(line, "línea de presupuesto") for line in lines]
    rows += [row(deadline, "plazo calculado") for deadline in deadlines]
    rows += [row(notice, "aviso") for notice in notices]
    return groups, portal_accounts, assignments, rows


def mark_user_deleted(user, actor):
    DeletedUser.objects.create(user=user, deleted_by=actor)
    user.is_active = False
    user.set_unusable_password()
    user.save(update_fields=["is_active", "password"])


@admin_required
@require_http_methods(["GET", "POST"])
def delete_preview(request, kind, pk):
    if kind not in TYPES:
        raise Http404
    model, label, destination = TYPES[kind]
    user_model = get_user_model()
    with transaction.atomic():
        actor = get_object_or_404(user_model.objects.select_for_update(), pk=request.user.pk, is_staff=True, is_active=True)
        if kind == "user":
            target = get_object_or_404(
                user_model.objects.select_for_update(of=("self",)),
                pk=pk, deletion__isnull=True,
            )
            if target.pk == actor.pk or target.is_staff or target.is_superuser:
                raise PermissionDenied("No se puede borrar una cuenta de administrador.")
            if is_portal_user(target):
                raise Http404
        else:
            target = get_object_or_404(model.objects.select_for_update(of=("self",)), pk=pk)

        groups, portal_accounts, assignments, rows = deletion_plan(kind, target)
        snapshot = {
            "actor": actor.pk, "kind": kind, "pk": pk,
            "rows": rows, "assignments": [row(item) for item in assignments],
        }
        assignees = (
            user_model.objects.filter(is_active=True, deletion__isnull=True, portal_account__isnull=True)
            .exclude(groups__name=PORTAL_GROUP).exclude(pk=target.pk if kind == "user" else None)
            .order_by("username")
        )
        form = forms.Form(request.POST or None)
        if assignments:
            form.fields["assignee"] = forms.ModelChoiceField(
                label="Reasignar tareas y eventos a", queryset=assignees,
            )
        stale = False
        if request.method == "POST":
            try:
                confirmed = signing.loads(request.POST.get("confirmation", ""), salt="accounts.delete", max_age=900)
            except signing.BadSignature:
                confirmed = None
            stale = confirmed != snapshot
            if not stale and form.is_valid():
                if assignments:
                    replacement = get_object_or_404(
                        assignees.select_for_update(of=("self",)), pk=form.cleaned_data["assignee"].pk,
                    )
                    Task.objects.filter(pk__in=[item.pk for item in assignments if isinstance(item, Task)]).update(assignee=replacement)
                    Event.objects.filter(pk__in=[item.pk for item in assignments if isinstance(item, Event)]).update(assignee=replacement)
                now = timezone.now()
                for cls, objects in groups.items():
                    if issubclass(cls, (Client, Matter, Document, Task, Event, Budget, EmailRecord)):
                        cls.all_objects.filter(pk__in=[obj.pk for obj in objects]).update(deleted_at=now, deleted_by=actor)
                if kind == "user":
                    mark_user_deleted(target, actor)
                for account in portal_accounts:
                    mark_user_deleted(account.user, actor)
                messages.success(request, f"El {label} se ha eliminado lógicamente.")
                return redirect(destination)
        token = signing.dumps(snapshot, salt="accounts.delete", compress=True)
    return render(request, "accounts/delete_confirm.html", {
        "target": target, "label": label, "rows": rows, "assignments": assignments,
        "form": form, "confirmation": token, "stale": stale, "destination": destination,
    })
