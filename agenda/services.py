from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .deadlines import refresh_deadlines
from .models import CalculatedDeadline, Event, SimulatedNotice, Task


ALERT_DAYS = 7


def deadline_warnings(user, matter=None):
    warnings = CalculatedDeadline.objects.filter(
        event__assignee=user, event__deleted_at__isnull=True,
        event__matter__deleted_at__isnull=True, event__matter__client__deleted_at__isnull=True,
    ).filter(
        Q(needs_review=True) | ~Q(last_error="")
    ).select_related("event")
    if matter is not None:
        warnings = warnings.filter(event__matter=matter)
    return warnings


def alerts_for_user(user, today=None, now=None):
    refresh_deadlines(user)
    now = now or timezone.now()
    today = today or timezone.localdate(now)
    last_day = today + timedelta(days=ALERT_DAYS)
    tasks = Task.objects.filter(
        assignee=user, status__in=[Task.Status.PENDING, Task.Status.IN_PROGRESS], due_date__lte=last_day
    ).select_related("matter")
    events = Event.objects.filter(
        assignee=user, status=Event.Status.PENDING, starts_at__date__lte=last_day
    ).filter(
        Q(kind=Event.Kind.DEADLINE)
        | Q(kind=Event.Kind.APPOINTMENT, starts_at__gte=now)
    ).filter(
        Q(calculated_deadline__isnull=True) | Q(calculated_deadline__last_error="")
    ).select_related("matter", "calculated_deadline")
    return tasks, events


def simulate_alerts(user, today=None):
    today = today or timezone.localdate()
    tasks, events = alerts_for_user(user, today)
    count = 0
    for task in tasks:
        _, created = SimulatedNotice.objects.get_or_create(user=user, task=task, local_date=today)
        count += int(created)
    for event in events:
        _, created = SimulatedNotice.objects.get_or_create(user=user, event=event, local_date=today)
        count += int(created)
    return count
