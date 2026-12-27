from django import forms

from clients.models import Client
from matters.forms import ClientMatterFormMixin
from matters.models import Matter

from .models import Document


class DocumentForm(ClientMatterFormMixin, forms.ModelForm):
    class Meta:
        model = Document
        fields = ["client", "matter", "title", "file", "notes", "visible_to_client"]
        widgets = {
            "notes": forms.TextInput(attrs={"placeholder": "Opcional"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.order_by("full_name")
        self.fields["matter"].queryset = Matter.objects.select_related("client").order_by(
            "reference"
        )
        self.fields["matter"].required = False

    def clean(self):
        cleaned_data = super().clean()
        client = cleaned_data.get("client")
        matter = cleaned_data.get("matter")
        if client and matter and matter.client_id != client.pk:
            self.add_error("matter", "El expediente no corresponde al cliente seleccionado.")
        return cleaned_data
