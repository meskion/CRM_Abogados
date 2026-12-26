from django import forms

from clients.models import Client
from matters.forms import ClientMatterFormMixin
from matters.models import Matter

from .services import MAX_BODY_LENGTH


class OutboundEmailForm(ClientMatterFormMixin, forms.Form):
    client = forms.ModelChoiceField(label="Cliente", queryset=Client.objects.order_by("full_name"))
    matter = forms.ModelChoiceField(label="Expediente", queryset=Matter.objects.select_related("client"), required=False)
    subject = forms.CharField(label="Asunto", max_length=255)
    body = forms.CharField(label="Mensaje", max_length=MAX_BODY_LENGTH, widget=forms.Textarea(attrs={"rows": 10}))

    def clean(self):
        cleaned_data = super().clean()
        client = cleaned_data.get("client")
        matter = cleaned_data.get("matter")
        if client and not client.email:
            self.add_error("client", "El cliente no tiene una dirección de correo.")
        if client and matter and matter.client_id != client.pk:
            self.add_error("matter", "El expediente no corresponde al cliente seleccionado.")
        return cleaned_data


class EmailAssociationForm(forms.Form):
    client = forms.ModelChoiceField(label="Cliente", queryset=Client.objects.order_by("full_name"), required=False)
    matter = forms.ModelChoiceField(label="Expediente", queryset=Matter.objects.select_related("client"), required=False)

    def clean(self):
        cleaned_data = super().clean()
        client = cleaned_data.get("client")
        matter = cleaned_data.get("matter")
        if matter and (not client or matter.client_id != client.pk):
            self.add_error("matter", "Selecciona el cliente al que pertenece el expediente.")
        return cleaned_data
