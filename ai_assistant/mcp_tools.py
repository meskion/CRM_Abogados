import hashlib
import json

from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from fastmcp import FastMCP

from agenda.forms import EventForm, TaskForm
from agenda.models import Event, Task
from budgets.models import Budget
from documents.models import Document
from matters.models import Matter
from portal.models import is_portal_user

from .document_text import extract_document
from .budget_tools import BudgetLineChange, save_budget
from .email_tools import prepare_email
from .models import ToolAction
from .services import anonymize


def scoped(user_id, matter_id):
    user = get_user_model().objects.get(pk=user_id, is_active=True)
    if is_portal_user(user):
        raise PermissionError("El portal de cliente no puede usar estas herramientas.")
    return user, Matter.objects.select_related("client").get(pk=matter_id)


def clean_value(value, matter):
    if isinstance(value, str):
        return anonymize(value, matter)
    if isinstance(value, dict):
        return {key: clean_value(item, matter) for key, item in value.items()}
    if isinstance(value, list):
        return [clean_value(item, matter) for item in value]
    return value


def limit_text(value):
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + " [texto truncado]"
    if isinstance(value, dict):
        return {key: limit_text(item) for key, item in value.items()}
    if isinstance(value, list):
        return [limit_text(item) for item in value]
    return value


def matter_data(user_id, matter_id):
    _, matter = scoped(user_id, matter_id)
    return limit_text(clean_value({"title": matter.title, "status": matter.get_status_display(), "description": matter.description}, matter))


def related_data(user_id, matter_id):
    user, matter = scoped(user_id, matter_id)
    budgets = Budget.objects.filter(matter=matter).prefetch_related("lines")[:10]
    data = {
        "budgets": [{
            "id": budget.pk, "date": budget.date.isoformat(), "status": budget.get_status_display(),
            "total": str(budget.total), "vat_rate": str(budget.vat_rate), "notes": budget.notes,
            "lines": [{"id": line.pk, "description": line.description, "quantity": str(line.quantity), "unit_price": str(line.unit_price)} for line in budget.lines.all()[:20]],
            "lines_truncated": len(budget.lines.all()) > 20,
        } for budget in budgets],
        "documents": list(Document.objects.filter(matter=matter).values("id", "title", "original_filename", "notes")[:20]),
        "tasks": [{
            "id": task.pk, "title": task.title, "description": task.description, "due_date": task.due_date.isoformat(),
            "status": task.status, "priority": task.priority, "assigned_to_current_user": task.assignee_id == user.pk,
        } for task in Task.objects.filter(matter=matter)[:20]],
        "events": [{
            "id": event.pk, "title": event.title, "description": event.description, "kind": event.kind,
            "starts_at": timezone.localtime(event.starts_at).isoformat(),
            "ends_at": timezone.localtime(event.ends_at).isoformat() if event.ends_at else None,
            "status": event.status,
        } for event in Event.objects.filter(matter=matter, assignee=user, calculated_deadline__isnull=True)[:20]],
        "limits": "Se muestran hasta 10 presupuestos con 20 líneas cada uno y 20 documentos, tareas y eventos. Los plazos calculados se consultan en la agenda, no en el asistente. Los textos se limitan a 500 caracteres.",
    }
    return limit_text(clean_value(data, matter))


def document_data(user_id, matter_id, document_id):
    _, matter = scoped(user_id, matter_id)
    document = Document.objects.filter(matter=matter, pk=document_id).first()
    if document is None:
        return {"error": "Documento no encontrado en el expediente seleccionado."}
    return clean_value(extract_document(document), matter)


def action_fingerprint(kind, matter_id, object_id, changes):
    raw = json.dumps([kind, matter_id, object_id, changes], sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def save_task(user_id, matter_id, request_id, task_id, changes):
    user, matter = scoped(user_id, matter_id)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        fingerprint = action_fingerprint("task", matter_id, task_id, changes)
        receipt = ToolAction.objects.filter(user=user, request_id=request_id, fingerprint=fingerprint).first()
        if receipt:
            return {"action": receipt.action, "id": receipt.object_id}
        task = Task.objects.select_for_update().filter(pk=task_id, matter=matter, assignee=user).first() if task_id else None
        if task_id and task is None:
            return {"error": "Tarea no encontrada o no asignada a tu usuario."}
        data = {
            "title": task.title if task else "", "description": task.description if task else "",
            "matter": matter.pk, "assignee": user.pk, "due_date": task.due_date.isoformat() if task else "",
            "status": task.status if task else Task.Status.PENDING,
            "priority": task.priority if task else Task.Priority.MEDIUM,
        }
        data.update({key: value for key, value in changes.items() if value is not None})
        form = TaskForm(data, instance=task)
        if not form.is_valid():
            return {"error": clean_value(form.errors.get_json_data(), matter)}
        task = form.save(commit=False)
        if not task.pk:
            task.created_by = user
        task.updated_by = user
        task.save()
        action = "tarea actualizada" if task_id else "tarea creada"
        ToolAction.objects.create(user=user, request_id=request_id, fingerprint=fingerprint, action=action, object_id=task.pk)
    return {"action": action, "id": task.pk}


def save_event(user_id, matter_id, request_id, event_id, changes):
    user, matter = scoped(user_id, matter_id)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        fingerprint = action_fingerprint("event", matter_id, event_id, changes)
        receipt = ToolAction.objects.filter(user=user, request_id=request_id, fingerprint=fingerprint).first()
        if receipt:
            return {"action": receipt.action, "id": receipt.object_id}
        event = Event.objects.select_for_update(of=("self",)).filter(pk=event_id, matter=matter, assignee=user).first() if event_id else None
        if event_id and event is None:
            return {"error": "Evento no encontrado o no asignado a tu usuario."}
        if event and hasattr(event, "calculated_deadline"):
            return {"error": "Los plazos calculados solo pueden modificarse desde la agenda."}
        data = {
            "title": event.title if event else "", "description": event.description if event else "",
            "matter": matter.pk, "assignee": user.pk, "kind": event.kind if event else "",
            "starts_at": timezone.localtime(event.starts_at).strftime("%Y-%m-%dT%H:%M") if event else "",
            "ends_at": timezone.localtime(event.ends_at).strftime("%Y-%m-%dT%H:%M") if event and event.ends_at else "",
            "status": event.status if event else Event.Status.PENDING,
            "visible_to_client": event.visible_to_client if event else False,
        }
        data.update({key: value for key, value in changes.items() if value is not None})
        form = EventForm(data, instance=event)
        if not form.is_valid():
            return {"error": clean_value(form.errors.get_json_data(), matter)}
        event = form.save(commit=False)
        if not event.pk:
            event.created_by = user
        event.updated_by = user
        event.save()
        action = "evento actualizado" if event_id else "evento creado"
        ToolAction.objects.create(user=user, request_id=request_id, fingerprint=fingerprint, action=action, object_id=event.pk)
    return {"action": action, "id": event.pk}


def build_server(user_id, matter_id, request_id):
    server = FastMCP("LexVeltia")

    @server.tool
    async def get_matter() -> dict:
        """Consulta los datos del expediente seleccionado."""
        return await sync_to_async(matter_data, thread_sensitive=True)(user_id, matter_id)

    @server.tool
    async def list_related() -> dict:
        """Consulta presupuestos, documentos, tareas y eventos visibles del expediente."""
        return await sync_to_async(related_data, thread_sensitive=True)(user_id, matter_id)

    @server.tool
    async def read_document(document_id: int) -> dict:
        """Lee el texto de un documento del expediente seleccionado por su identificador."""
        return await sync_to_async(document_data, thread_sensitive=True)(user_id, matter_id, document_id)

    @server.tool
    async def create_task(title: str, due_date: str, description: str = "", priority: str = "medium") -> dict:
        """Crea una tarea propia. due_date usa AAAA-MM-DD; priority: low, medium, high o urgent."""
        changes = {"title": title, "due_date": due_date, "description": description, "priority": priority}
        return await sync_to_async(save_task, thread_sensitive=True)(user_id, matter_id, request_id, None, changes)

    @server.tool
    async def update_task(task_id: int, title: str | None = None, due_date: str | None = None, description: str | None = None, priority: str | None = None, status: str | None = None) -> dict:
        """Modifica una tarea propia. status: pending, in_progress o completed."""
        changes = {"title": title, "due_date": due_date, "description": description, "priority": priority, "status": status}
        return await sync_to_async(save_task, thread_sensitive=True)(user_id, matter_id, request_id, task_id, changes)

    @server.tool
    async def create_event(title: str, kind: str, starts_at: str, description: str = "", ends_at: str = "") -> dict:
        """Crea un evento propio; kind es appointment o deadline y las fechas locales usan AAAA-MM-DDTHH:MM."""
        changes = {"title": title, "kind": kind, "starts_at": starts_at, "description": description, "ends_at": ends_at}
        return await sync_to_async(save_event, thread_sensitive=True)(user_id, matter_id, request_id, None, changes)

    @server.tool
    async def update_event(event_id: int, title: str | None = None, kind: str | None = None, starts_at: str | None = None, ends_at: str | None = None, description: str | None = None, status: str | None = None) -> dict:
        """Modifica un evento propio; status: pending, completed o cancelled."""
        changes = {"title": title, "kind": kind, "starts_at": starts_at, "ends_at": ends_at, "description": description, "status": status}
        return await sync_to_async(save_event, thread_sensitive=True)(user_id, matter_id, request_id, event_id, changes)

    @server.tool
    async def create_budget(lines: list[BudgetLineChange], date: str | None = None, vat_rate: str | None = None, notes: str | None = None) -> dict:
        """Crea un presupuesto borrador para el expediente. Los importes y cantidades son decimales como texto."""
        changes = {"lines": [line.model_dump(exclude_unset=True) for line in lines], "date": date, "vat_rate": vat_rate, "notes": notes}
        return await sync_to_async(save_budget, thread_sensitive=True)(user_id, matter_id, request_id, None, changes)

    @server.tool
    async def update_budget(budget_id: int, lines: list[BudgetLineChange] | None = None, date: str | None = None, status: str | None = None, vat_rate: str | None = None, notes: str | None = None) -> dict:
        """Modifica un presupuesto del expediente. Las líneas no mencionadas se conservan; usa su id para editarlas o eliminarlas con delete=true. status: draft, sent, accepted o rejected."""
        changes = {"lines": [line.model_dump(exclude_unset=True) for line in lines] if lines is not None else None, "date": date, "status": status, "vat_rate": vat_rate, "notes": notes}
        return await sync_to_async(save_budget, thread_sensitive=True)(user_id, matter_id, request_id, budget_id, changes)

    @server.tool
    async def prepare_client_email(subject: str, body: str) -> dict:
        """Prepara un correo de texto para el cliente del expediente. Usa {{cliente}} para insertar su nombre localmente. El envío exige confirmación del usuario."""
        return await sync_to_async(prepare_email, thread_sensitive=True)(user_id, matter_id, request_id, subject, body)

    return server

