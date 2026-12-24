from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import override

from matters.models import Matter

from .forms import BudgetForm, BudgetLineFormSet
from .models import Budget


@login_required
@override("es")
def budget_list(request):
    budgets = Budget.objects.select_related("client", "matter")
    return render(request, "budgets/budget_list.html", {"budgets": budgets})


def get_budget(pk):
    return get_object_or_404(Budget.objects.select_related("client", "matter").prefetch_related("lines"), pk=pk)


@login_required
@override("es")
def budget_detail(request, pk):
    return render(request, "budgets/budget_detail.html", {"budget": get_budget(pk)})


@login_required
@override("es")
def budget_print(request, pk):
    return render(request, "budgets/budget_print.html", {"budget": get_budget(pk)})


@login_required
@override("es")
def budget_form(request, pk=None):
    budget = get_object_or_404(Budget, pk=pk) if pk else None
    initial = {"client": request.GET.get("client"), "matter": request.GET.get("matter")}
    form = BudgetForm(request.POST if request.method == "POST" else None, instance=budget, initial=initial if budget is None else None)
    formset = BudgetLineFormSet(request.POST if request.method == "POST" else None, instance=budget)
    if request.method == "POST":
        form_valid = form.is_valid()
        formset_valid = formset.is_valid()
        if form_valid and formset_valid:
            with transaction.atomic():
                selected_matter = form.cleaned_data["matter"]
                if selected_matter:
                    selected_matter = get_object_or_404(Matter.objects.select_for_update(), pk=selected_matter.pk)
                    if selected_matter.client_id != form.cleaned_data["client"].pk:
                        form.add_error("matter", "El expediente no corresponde al cliente seleccionado.")
                if not form.errors:
                    saved_budget = form.save(commit=False)
                    if budget is None:
                        saved_budget.created_by = request.user
                    saved_budget.updated_by = request.user
                    saved_budget.save()
                    formset.instance = saved_budget
                    formset.save()
                    messages.success(request, "El presupuesto se ha guardado.")
                    return redirect("budgets:detail", pk=saved_budget.pk)
    return render(request, "budgets/budget_form.html", {"form": form, "formset": formset, "budget": budget})
