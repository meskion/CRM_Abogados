from django import forms
from django.contrib.auth import get_user_model

from portal.models import PORTAL_GROUP

from .models import Event, Task


class AssigneeFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = (
            get_user_model().objects.filter(is_active=True, portal_account__isnull=True)
            .exclude(groups__name=PORTAL_GROUP).order_by("username")
        )


class TaskForm(AssigneeFormMixin, forms.ModelForm):
    class Meta:
        model = Task
        fields = ["title", "matter", "assignee", "due_date", "status", "priority", "description"]
        widgets = {
            "due_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "description": forms.Textarea(attrs={"rows": 4}),
        }


class EventForm(AssigneeFormMixin, forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "kind", "matter", "assignee", "starts_at", "ends_at", "status", "description", "visible_to_client"]
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("starts_at", "ends_at"):
            self.fields[field].input_formats = ["%Y-%m-%dT%H:%M"]
