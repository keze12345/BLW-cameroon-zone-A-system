from django import forms

from leaders.forms import MemberForm

from .models import Service


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ["name", "date"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class FirstTimerForm(MemberForm):
    class Meta(MemberForm.Meta):
        fields = ["first_name", "last_name", "gender", "phone"]
