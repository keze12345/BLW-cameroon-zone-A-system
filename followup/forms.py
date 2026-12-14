from django import forms

from .models import FollowUp, FollowUpLog


class LogForm(forms.Form):
    action = forms.ChoiceField(choices=FollowUpLog.Action.choices, label="What did you do?")
    note = forms.CharField(required=False, label="Notes", widget=forms.Textarea(attrs={"rows": 3}))
    status = forms.ChoiceField(choices=FollowUp.Status.choices, label="Update status")
