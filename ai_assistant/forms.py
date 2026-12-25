from django import forms

from matters.models import Matter


class QuestionForm(forms.Form):
    matter = forms.ModelChoiceField(label="Expediente", queryset=Matter.objects.select_related("client"))
    question = forms.CharField(label="Consulta o encargo", max_length=4000, widget=forms.Textarea)
    history = forms.CharField(required=False, max_length=16000, widget=forms.HiddenInput, strip=False)


class ReviewForm(forms.Form):
    matter = forms.ModelChoiceField(queryset=Matter.objects.all(), widget=forms.HiddenInput)
    review_token = forms.CharField(widget=forms.HiddenInput)
    payload = forms.CharField(label="Texto que se enviará a Google", max_length=20000, widget=forms.Textarea, strip=False)
    confirmed = forms.BooleanField(label="He revisado el texto y confirmo que contiene únicamente datos ficticios.")

    def clean_payload(self):
        payload = self.cleaned_data["payload"]
        if not payload.strip():
            raise forms.ValidationError("Introduce una consulta antes de continuar.")
        return payload
