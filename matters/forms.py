from django import forms

from clients.models import Client

from .models import Matter


class ClientMatterSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        matter = getattr(value, "instance", None)
        if matter is not None:
            option["attrs"]["data-client-id"] = matter.client_id
        return option


class ClientMatterFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["matter"]
        field.widget = ClientMatterSelect(attrs={
            **field.widget.attrs,
            "data-client-field": self.add_prefix("client"),
        })
        field.widget.choices = field.choices


class MatterForm(forms.ModelForm):
    class Meta:
        model = Matter
        fields = ["reference", "title", "client", "status", "description"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.order_by("full_name")

    def clean_client(self):
        client = self.cleaned_data["client"]
        if self.instance.pk and self.instance.client_id != client.pk:
            if self.instance.budgets.exists():
                raise forms.ValidationError("No se puede cambiar el cliente de un expediente con presupuestos vinculados.")
            if self.instance.emailrecord_set.exists():
                raise forms.ValidationError("No se puede cambiar el cliente de un expediente con correos vinculados.")
        return client
