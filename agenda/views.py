from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .deadlines import AndalusianCalendar, CalendarError, calculate_deadline, deadline_datetime, refresh_deadlines
from .forms import CalculatedDeadlineForm, EventForm, TaskForm
from .models import CalculatedDeadline, Event, Task
from .services import deadline_warnings, simulate_alerts


def calendar_period(mode, selected):
    if mode == "day":
        return selected, selected + timedelta(days=1), selected - timedelta(days=1), selected + timedelta(days=1)
    if mode == "week":
        start = selected - timedelta(days=selected.weekday())
        return start, start + timedelta(days=7), selected - timedelta(days=7), selected + timedelta(days=7)
    if mode == "month":
        start = selected.replace(day=1)
        following = (start + timedelta(days=32)).replace(day=1)
        previous = start - timedelta(days=1)
        return start, following, previous, following
    raise Http404("Vista de agenda no encontrada.")


@login_required
def calendar_view(request):
    mode = request.GET.get("view", "month")
    try:
        selected = date.fromisoformat(request.GET["date"]) if request.GET.get("date") else timezone.localdate()
        start, end, previous, following = calendar_period(mode, selected)
    except (ValueError, OverflowError):
        raise Http404("Fecha de agenda no válida.")
    refresh_deadlines(request.user)
    tasks = Task.objects.filter(assignee=request.user, due_date__gte=start, due_date__lt=end).select_related("matter")
    events = Event.objects.filter(assignee=request.user, starts_at__date__gte=start, starts_at__date__lt=end).filter(
        Q(calculated_deadline__isnull=True) | Q(calculated_deadline__last_error="")
    ).select_related("matter", "calculated_deadline")
    days = {start + timedelta(days=n): [] for n in range((end - start).days)}
    for task in tasks:
        days[task.due_date].append({"object": task, "type": "task"})
    for event in events:
        day = timezone.localtime(event.starts_at).date()
        days[day].append({"object": event, "type": "event"})
    return render(request, "agenda/calendar.html", {
        "mode": mode, "selected": selected, "previous": previous, "following": following,
        "days": days.items(), "today": timezone.localdate(),
        "leading_blanks": range(start.weekday()) if mode == "month" else (),
        "deadline_warnings": deadline_warnings(request.user),
    })


@login_required
def task_list(request):
    scope = request.GET.get("scope", "mine")
    status_filter = request.GET.get("status", "all")
    if scope not in ("mine", "office") or status_filter not in ("all", *Task.Status.values):
        raise Http404("Filtro de tareas no válido.")
    tasks = Task.objects.select_related("matter", "assignee")
    if scope == "mine":
        tasks = tasks.filter(assignee=request.user)
    if status_filter != "all":
        tasks = tasks.filter(status=status_filter)
    tasks = tasks.order_by(
        Case(
            When(priority=Task.Priority.URGENT, then=Value(0)),
            When(priority=Task.Priority.HIGH, then=Value(1)),
            When(priority=Task.Priority.MEDIUM, then=Value(2)),
            When(priority=Task.Priority.LOW, then=Value(3)),
            default=Value(4), output_field=IntegerField(),
        ),
        "due_date", "title", "pk",
    )
    columns = [
        {"value": value, "label": label, "tasks": []}
        for value, label in Task.Status.choices if status_filter in ("all", value)
    ]
    by_status = {column["value"]: column["tasks"] for column in columns}
    for task in tasks:
        by_status[task.status].append(task)
    return render(request, "agenda/task_list.html", {
        "columns": columns, "scope": scope, "status_filter": status_filter,
        "statuses": Task.Status.choices,
    })


@login_required
def task_detail(request, pk):
    task = get_object_or_404(Task.objects.select_related("matter", "assignee"), pk=pk)
    scope = request.GET.get("scope", "mine")
    status_filter = request.GET.get("status", "all")
    if scope not in ("mine", "office") or status_filter not in ("all", *Task.Status.values):
        raise Http404("Filtro de tareas no válido.")
    return render(request, "agenda/detail.html", {"task": task, "scope": scope, "status_filter": status_filter})


@login_required
@require_POST
def task_status(request, pk):
    status = request.POST.get("status", "")
    if status not in Task.Status.values:
        raise Http404("Estado de tarea no válido.")
    scope = request.POST.get("scope", "mine")
    status_filter = request.POST.get("status_filter", "all")
    if scope not in ("mine", "office") or status_filter not in ("all", *Task.Status.values):
        raise Http404("Filtro de tareas no válido.")
    updated = Task.objects.filter(pk=pk, assignee=request.user).update(
        status=status, updated_by=request.user, updated_at=timezone.now()
    )
    if not updated:
        raise Http404("Tarea no encontrada.")
    messages.success(request, "El estado de la tarea se ha actualizado.")
    return redirect(f"{reverse('agenda:tasks')}?{urlencode({'scope': scope, 'status': status_filter})}")


@login_required
def event_detail(request, pk):
    refresh_deadlines(request.user)
    event = get_object_or_404(Event.objects.select_related("matter", "assignee", "calculated_deadline"), pk=pk, assignee=request.user)
    return render(request, "agenda/detail.html", {"event": event})


@login_required
def task_form(request, pk=None):
    task = get_object_or_404(Task, pk=pk, assignee=request.user) if pk else None
    initial = {} if task else {"assignee": request.user, "matter": request.GET.get("matter")}
    form = TaskForm(request.POST or None, instance=task, initial=initial)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        if not task.pk:
            task.created_by = request.user
        task.updated_by = request.user
        task.save()
        messages.success(request, "La tarea se ha guardado.")
        return redirect("agenda:tasks")
    return render(request, "agenda/form.html", {"form": form, "object_name": "tarea", "is_edit": bool(pk)})


@login_required
def event_form(request, pk=None):
    event = get_object_or_404(Event, pk=pk, assignee=request.user) if pk else None
    if event and hasattr(event, "calculated_deadline"):
        return redirect("agenda:calculated_edit", pk=event.pk)
    initial = {} if event else {"assignee": request.user, "matter": request.GET.get("matter"), "kind": Event.Kind.APPOINTMENT}
    form = EventForm(request.POST or None, instance=event, initial=initial)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        if not event.pk:
            event.created_by = request.user
        event.updated_by = request.user
        event.save()
        messages.success(request, "El evento se ha guardado.")
        return redirect("agenda:calendar")
    return render(request, "agenda/form.html", {"form": form, "object_name": "evento", "is_edit": bool(pk)})


@login_required
@require_GET
def deadline_municipalities(request):
    province = request.GET.get("province", "")
    if province not in CalculatedDeadline.Province.values:
        return JsonResponse({"error": "Selecciona una provincia válida."}, status=400)
    try:
        municipalities = AndalusianCalendar().municipalities(province)
    except CalendarError as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    return JsonResponse({"municipalities": sorted(municipalities)})


@login_required
def calculated_deadline_form(request, pk=None):
    event = get_object_or_404(Event.objects.select_related("calculated_deadline"), pk=pk, assignee=request.user) if pk else None
    if event and not hasattr(event, "calculated_deadline"):
        raise Http404
    deadline = event.calculated_deadline if event else None
    initial = {
        "assignee": event.assignee_id if event else request.user.pk,
        "matter": event.matter_id if event else request.GET.get("matter"),
    }
    if event:
        initial.update({
            "title": event.title, "status": event.status, "description": event.description,
            "notification_date": deadline.notification_date, "working_days": deadline.working_days,
            "province": deadline.province, "municipality": deadline.municipality,
        })
    loading_municipalities = request.method == "POST" and "load_municipalities" in request.POST
    if loading_municipalities:
        initial.update(request.POST.dict())
    calendar = AndalusianCalendar()
    form = CalculatedDeadlineForm(None if loading_municipalities else request.POST or None, initial=initial, calendar=calendar)
    preview = None
    if request.method == "POST" and not loading_municipalities and form.is_valid():
        data = form.cleaned_data
        try:
            result, fingerprint, excluded = calculate_deadline(
                data["notification_date"], data["working_days"], data["province"], data["municipality"],
                calendar,
            )
        except CalendarError as exc:
            form.add_error(None, str(exc))
        else:
            snapshot = {
                "user": request.user.pk, "event": event.pk if event else None,
                "title": data["title"], "matter": data["matter"].pk, "assignee": data["assignee"].pk,
                "notification_date": data["notification_date"].isoformat(), "working_days": data["working_days"],
                "province": data["province"], "municipality": data["municipality"],
                "status": data["status"], "description": data["description"],
                "result": result.isoformat(), "fingerprint": fingerprint,
            }
            token = request.POST.get("confirmation")
            confirmed = False
            if token:
                try:
                    confirmed = signing.loads(token, salt="agenda.deadline-preview", max_age=900) == snapshot
                except signing.BadSignature:
                    confirmed = False
                if not confirmed:
                    form.add_error(None, "Los datos o el calendario han cambiado, o la vista previa ha caducado. Revisa el nuevo resultado.")
            if not confirmed:
                preview = {
                    "result": result, "excluded": excluded,
                    "token": signing.dumps(snapshot, salt="agenda.deadline-preview"),
                }
            else:
                with transaction.atomic():
                    if event is None:
                        event = Event(kind=Event.Kind.DEADLINE, created_by=request.user)
                    event.title = data["title"]
                    event.matter = data["matter"]
                    event.assignee = data["assignee"]
                    event.status = data["status"]
                    event.description = data["description"]
                    event.starts_at = deadline_datetime(result)
                    event.updated_by = request.user
                    event.full_clean()
                    event.save()
                    CalculatedDeadline.objects.update_or_create(event=event, defaults={
                        "notification_date": data["notification_date"], "working_days": data["working_days"],
                        "province": data["province"], "municipality": data["municipality"],
                        "calendar_fingerprint": fingerprint, "needs_review": False, "last_error": "",
                        "checked_at": timezone.now(),
                    })
                messages.success(request, "El plazo orientativo se ha calculado y guardado. Revísalo antes de utilizarlo.")
                if event.assignee_id != request.user.pk:
                    return redirect("agenda:calendar")
                return redirect("agenda:event_detail", pk=event.pk)
    return render(request, "agenda/calculated_form.html", {"form": form, "is_edit": bool(event), "preview": preview})


@login_required
@require_POST
def acknowledge_deadline(request, pk):
    deadline = get_object_or_404(
        CalculatedDeadline.objects.select_related("event"), event_id=pk, event__assignee=request.user,
        event__deleted_at__isnull=True, event__matter__deleted_at__isnull=True,
        event__matter__client__deleted_at__isnull=True,
    )
    refresh_deadlines(request.user, deadline.event.matter)
    with transaction.atomic():
        deadline = get_object_or_404(
            CalculatedDeadline.objects.select_for_update(), event_id=pk, event__assignee=request.user,
        )
        if deadline.last_error:
            messages.error(request, "No se puede confirmar la revisión mientras falle el calendario.")
        elif request.POST.get("fingerprint") != deadline.calendar_fingerprint:
            messages.error(request, "El calendario ha cambiado de nuevo. Revisa el resultado actualizado.")
        else:
            deadline.needs_review = False
            deadline.save(update_fields=["needs_review"])
            messages.success(request, "Se ha marcado el cambio del calendario como revisado.")
    return redirect("agenda:event_detail", pk=pk)


@login_required
@require_POST
def simulate_notices(request):
    count = simulate_alerts(request.user)
    return render(request, "agenda/_simulation_result.html", {"count": count})
