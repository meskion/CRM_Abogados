from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory

from matters.forms import ClientMatterFormMixin

from .models import Budget, BudgetLine


class BudgetForm(ClientMatterFormMixin, forms.ModelForm):
    class Meta:
        model = Budget
        fields = ["client", "matter", "date", "status", "vat_rate", "notes"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].input_formats = ["%Y-%m-%d"]
        self.fields["matter"].queryset = self.fields["matter"].queryset.select_related("client").order_by("reference")


class BudgetLineForm(forms.ModelForm):
    class Meta:
        model = BudgetLine
        fields = ["description", "quantity", "unit_price"]


class BaseBudgetLineFormSet(BaseInlineFormSet):
    default_error_messages = {
        "too_few_forms": "Añade al menos un concepto.",
        "too_many_forms": "El presupuesto no puede tener más de %(num)s conceptos.",
    }


BudgetLineFormSet = inlineformset_factory(
    Budget, BudgetLine, form=BudgetLineForm, formset=BaseBudgetLineFormSet, extra=1, can_delete=True,
    min_num=1, validate_min=True, max_num=50, validate_max=True,
)
