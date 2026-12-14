from django import forms

from .models import Recognition


class RecognitionForm(forms.ModelForm):
    class Meta:
        model = Recognition
        fields = ["category", "recipient", "citation"]
