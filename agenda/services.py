from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Event, SimulatedNotice, Task


ALERT_DAYS = 7


def alerts_for_user(user, today=None, now=None):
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
    ).select_related("matter")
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
