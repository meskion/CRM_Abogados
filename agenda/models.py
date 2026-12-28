from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from accounts.soft_delete import SoftDeleteModel


class Task(SoftDeleteModel):
    deleted_parents = ("matter", "matter__client")
    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        IN_PROGRESS = "in_progress", "En curso"
        COMPLETED = "completed", "Completada"

    class Priority(models.TextChoices):
        LOW = "low", "Baja"
        MEDIUM = "medium", "Media"
        HIGH = "high", "Alta"
        URGENT = "urgent", "Urgente"

    title = models.CharField("título", max_length=180)
    description = models.TextField("descripción", blank=True)
    matter = models.ForeignKey("matters.Matter", on_delete=models.PROTECT, verbose_name="expediente")
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="responsable", related_name="assigned_tasks")
    due_date = models.DateField("fecha de vencimiento")
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.PENDING)
    priority = models.CharField("prioridad", max_length=8, choices=Priority.choices, default=Priority.MEDIUM)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_tasks")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_tasks")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "title"]

    def __str__(self):
        return self.title


class Event(SoftDeleteModel):
    deleted_parents = ("matter", "matter__client")
    class Kind(models.TextChoices):
        APPOINTMENT = "appointment", "Cita"
        DEADLINE = "deadline", "Vencimiento"

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        COMPLETED = "completed", "Completado"
        CANCELLED = "cancelled", "Cancelado"

    title = models.CharField("título", max_length=180)
    kind = models.CharField("tipo", max_length=12, choices=Kind.choices)
    description = models.TextField("descripción", blank=True)
    matter = models.ForeignKey("matters.Matter", on_delete=models.PROTECT, verbose_name="expediente", null=True, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="responsable", related_name="assigned_events")
    starts_at = models.DateTimeField("fecha y hora")
    ends_at = models.DateTimeField("fin de la cita", null=True, blank=True)
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.PENDING)
    visible_to_client = models.BooleanField(
        "visible para el cliente", default=False,
        help_text="Solo para citas con expediente. El cliente no verá la descripción interna.",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_events")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_events")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "title"]

    def clean(self):
        super().clean()
        if self.kind == self.Kind.DEADLINE and not self.matter_id:
            raise ValidationError({"matter": "Selecciona un expediente para el vencimiento."})
        if self.kind == self.Kind.DEADLINE and self.ends_at:
            raise ValidationError({"ends_at": "Un vencimiento no tiene fecha de fin."})
        if self.visible_to_client and (self.kind != self.Kind.APPOINTMENT or not self.matter_id):
            raise ValidationError({"visible_to_client": "Solo se pueden compartir citas vinculadas a un expediente."})
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "El fin debe ser posterior al inicio."})

    def __str__(self):
        return self.title


class CalculatedDeadline(models.Model):
    class Province(models.TextChoices):
        ALMERIA = "ALMERÍA", "Almería"
        CADIZ = "CÁDIZ", "Cádiz"
        CORDOBA = "CÓRDOBA", "Córdoba"
        GRANADA = "GRANADA", "Granada"
        HUELVA = "HUELVA", "Huelva"
        JAEN = "JAÉN", "Jaén"
        MALAGA = "MÁLAGA", "Málaga"
        SEVILLA = "SEVILLA", "Sevilla"

    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name="calculated_deadline")
    notification_date = models.DateField("fecha efectiva de notificación")
    working_days = models.PositiveSmallIntegerField("días hábiles")
    province = models.CharField("provincia", max_length=20, choices=Province.choices)
    municipality = models.CharField("municipio del órgano judicial", max_length=120)
    calendar_fingerprint = models.CharField(max_length=64)
    needs_review = models.BooleanField(default=False)
    last_error = models.CharField(max_length=300, blank=True)
    checked_at = models.DateTimeField()


class SimulatedNotice(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, null=True, blank=True)
    local_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(task__isnull=False, event__isnull=True) | Q(task__isnull=True, event__isnull=False)),
                name="notice_exactly_one_item",
            ),
            models.UniqueConstraint(fields=["user", "task", "local_date"], name="notice_unique_task_day"),
            models.UniqueConstraint(fields=["user", "event", "local_date"], name="notice_unique_event_day"),
        ]
