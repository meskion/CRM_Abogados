from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from budgets.forms import BudgetForm, BudgetLineFormSet
from budgets.models import Budget

from .models import ToolAction


class BudgetLineChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, description="Identificador de una línea existente; omitir para añadir una línea.")
    description: str | None = None
    quantity: str | None = None
    unit_price: str | None = None
    delete: bool = Field(default=False, description="Eliminar explícitamente esta línea existente.")


def save_budget(user_id, matter_id, request_id, budget_id, changes):
    from .mcp_tools import action_fingerprint, clean_value, scoped

    user, matter = scoped(user_id, matter_id)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        fingerprint = action_fingerprint("budget", matter_id, budget_id, changes)
        receipt = ToolAction.objects.filter(user=user, request_id=request_id, fingerprint=fingerprint).first()
        if receipt:
            return {"action": receipt.action, "id": receipt.object_id}

        if budget_id is not None:
            budget = Budget.objects.select_for_update(of=("self",)).filter(pk=budget_id, matter=matter).first()
            if budget is None:
                return {"error": "Presupuesto no encontrado en el expediente seleccionado."}
        else:
            budget = Budget(client=matter.client, matter=matter, created_by=user, updated_by=user)

        existing = list(budget.lines.all()) if budget.pk else []
        rows = [{
            "id": line.pk, "description": line.description,
            "quantity": str(line.quantity), "unit_price": str(line.unit_price),
        } for line in existing]
        by_id = {row["id"]: row for row in rows}
        seen = set()
        for change in changes.get("lines") or []:
            line_id = change.get("id")
            if line_id is not None:
                if line_id not in by_id or line_id in seen:
                    return {"error": "Una línea no pertenece al presupuesto o está repetida."}
                seen.add(line_id)
                row = by_id[line_id]
            else:
                if change.get("delete"):
                    return {"error": "Solo se pueden eliminar líneas existentes."}
                row = {"description": "", "quantity": "", "unit_price": ""}
                rows.append(row)
            for key in ("description", "quantity", "unit_price"):
                if change.get(key) is not None:
                    row[key] = change[key]
            if change.get("delete"):
                row["DELETE"] = "on"

        data = {
            "client": matter.client_id, "matter": matter.pk,
            "date": changes["date"] if changes.get("date") is not None else (budget.date.isoformat() if budget.pk else timezone.localdate().isoformat()),
            "status": changes["status"] if changes.get("status") is not None else budget.status,
            "vat_rate": changes.get("vat_rate") if changes.get("vat_rate") is not None else str(budget.vat_rate),
            "notes": changes.get("notes") if changes.get("notes") is not None else budget.notes,
            "lines-TOTAL_FORMS": str(len(rows)), "lines-INITIAL_FORMS": str(len(existing)),
        }
        for index, row in enumerate(rows):
            for key, value in row.items():
                data[f"lines-{index}-{key}"] = value
        form = BudgetForm(data, instance=budget)
        formset = BudgetLineFormSet(data, instance=budget)
        valid_form = form.is_valid()
        valid_lines = formset.is_valid()
        if not valid_form or not valid_lines:
            return {"error": clean_value({
                "presupuesto": form.errors.get_json_data(),
                "conceptos": [line.errors.get_json_data() for line in formset.forms],
                "general": list(formset.non_form_errors()),
            }, matter)}

        budget = form.save(commit=False)
        budget.updated_by = user
        budget.save()
        formset.instance = budget
        formset.save()
        action = "presupuesto actualizado" if budget_id is not None else "presupuesto creado"
        ToolAction.objects.create(user=user, request_id=request_id, fingerprint=fingerprint, action=action, object_id=budget.pk)
    return {"action": action, "id": budget.pk}
