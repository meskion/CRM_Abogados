from django import forms

from clients.models import Client

from .models import Matter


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
