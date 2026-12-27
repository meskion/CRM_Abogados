from django import forms
from django.contrib.auth import get_user_model
from django.core.validators import MaxLengthValidator

from portal.models import PORTAL_GROUP

from matters.models import Matter

from .deadlines import AndalusianCalendar, CalendarError
from .models import CalculatedDeadline, Event, Task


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


class MunicipalityChoiceField(forms.ChoiceField):
    def to_python(self, value):
        return super().to_python(value).strip().upper()


class CalculatedDeadlineForm(AssigneeFormMixin, forms.Form):
    title = forms.CharField(label="Título", max_length=180)
    matter = forms.ModelChoiceField(label="Expediente", queryset=Matter.objects.all())
    assignee = forms.ModelChoiceField(label="Responsable", queryset=get_user_model().objects.none())
    notification_date = forms.DateField(
        label="Fecha efectiva de notificación",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Introduce la fecha efectiva, no necesariamente la fecha de recepción.",
    )
    working_days = forms.IntegerField(label="Días hábiles", min_value=1, max_value=60)
    province = forms.ChoiceField(
        label="Provincia del órgano judicial",
        choices=[("", "Selecciona una provincia"), *CalculatedDeadline.Province.choices],
    )
    municipality = MunicipalityChoiceField(
        label="Municipio del órgano judicial",
        choices=[("", "Selecciona primero una provincia")],
        help_text="Municipios facilitados por la API de la Junta de Andalucía.",
        validators=[MaxLengthValidator(120)],
    )
    status = forms.ChoiceField(label="Estado", choices=Event.Status.choices, initial=Event.Status.PENDING)
    description = forms.CharField(label="Descripción", required=False, widget=forms.Textarea(attrs={"rows": 4}))
    scope_confirmed = forms.BooleanField(
        label="Confirmo que es un plazo civil ordinario en días hábiles, sin urgencia, suspensión ni habilitación especial",
        help_text="El cálculo es orientativo, solo para datos ficticios y no sustituye la revisión jurídica.",
    )

    def __init__(self, *args, calendar=None, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound:
            municipality_key = self.add_prefix("municipality")
            value = self.data.get(municipality_key)
            if value is not None:
                self.data = self.data.copy()
                self.data[municipality_key] = value.strip().upper()
        self.calendar = calendar or AndalusianCalendar()
        self.municipality_error = ""
        province = self.data.get(self.add_prefix("province")) if self.is_bound else self.initial.get("province")
        if province in CalculatedDeadline.Province.values:
            try:
                municipalities = self.calendar.municipalities(province)
            except CalendarError as exc:
                self.municipality_error = str(exc)
            else:
                self.fields["municipality"].choices = [
                    ("", "Selecciona un municipio"),
                    *((name, name) for name in sorted(municipalities)),
                ]

    def clean(self):
        cleaned_data = super().clean()
        if self.municipality_error:
            self.add_error(None, self.municipality_error)
        return cleaned_data
