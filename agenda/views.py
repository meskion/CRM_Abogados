from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import EventForm, TaskForm
from .models import Event, Task
from .services import simulate_alerts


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
    tasks = Task.objects.filter(assignee=request.user, due_date__gte=start, due_date__lt=end).select_related("matter")
    events = Event.objects.filter(assignee=request.user, starts_at__date__gte=start, starts_at__date__lt=end).select_related("matter")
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
    })


@login_required
def task_list(request):
    tasks = Task.objects.filter(assignee=request.user).select_related("matter")
    return render(request, "agenda/task_list.html", {"tasks": tasks})


@login_required
def task_detail(request, pk):
    task = get_object_or_404(Task.objects.select_related("matter", "assignee"), pk=pk, assignee=request.user)
    return render(request, "agenda/detail.html", {"task": task})


@login_required
def event_detail(request, pk):
    event = get_object_or_404(Event.objects.select_related("matter", "assignee"), pk=pk, assignee=request.user)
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
@require_POST
def simulate_notices(request):
    count = simulate_alerts(request.user)
    return render(request, "agenda/_simulation_result.html", {"count": count})
