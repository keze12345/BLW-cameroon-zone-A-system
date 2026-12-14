from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone

from people.models import Person
from structure.models import CellMembership

from .models import CellReport, ReportActivity, ReportPartnership, SoulWon

MONEY = ["offerings", "tithes", "thanksgiving", "seed", "first_fruit"]


def date_widget():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class NewReportForm(forms.Form):
    cell = forms.ModelChoiceField(queryset=None)
    date = forms.DateField(initial=timezone.localdate, widget=date_widget())
    meeting_type = forms.CharField(
        max_length=60, initial="Cell meeting", widget=forms.TextInput(attrs={"list": "types"}))

    def __init__(self, *args, cells, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cell"].queryset = cells
        if cells.count() == 1:
            self.fields["cell"].initial = cells.first().pk

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date > timezone.localdate():
            raise forms.ValidationError("The meeting date cannot be in the future.")
        return date

    def clean_meeting_type(self):
        return " ".join(self.cleaned_data["meeting_type"].split())


class ReportForm(forms.ModelForm):
    class Meta:
        model = CellReport
        fields = [
            "duration", "attendees", "total_attendance", "first_timers", "saved",
            "filled_with_holy_ghost", *MONEY, "finance_date_submitted", "finance_collected_by",
            "number_of_partners", "partnership_date_submitted", "partnership_collected_by",
            "testimonies", "plans", "challenges",
            "brethren_in_activity_department", "brethren_with_responsibility",
        ]
        widgets = {
            "attendees": forms.CheckboxSelectMultiple,
            "finance_date_submitted": date_widget(),
            "partnership_date_submitted": date_widget(),
            "testimonies": forms.Textarea(attrs={"rows": 4}),
            "plans": forms.Textarea(attrs={"rows": 4}),
            "challenges": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, cell, **kwargs):
        super().__init__(*args, **kwargs)
        ids = CellMembership.objects.filter(cell=cell).values("person_id")
        people = self.fields["attendees"]
        people.queryset = Person.objects.filter(pk__in=ids).order_by("first_name", "last_name")
        people.label = "Members present"
        people.label_from_instance = lambda p: p.full_name
        for name in MONEY:
            self.fields[name].label = f"{self.fields[name].label} (FCFA)"
        self.fields["finance_date_submitted"].label = "Date submitted"
        self.fields["finance_collected_by"].label = "Collected by"
        self.fields["partnership_date_submitted"].label = "Date submitted"
        self.fields["partnership_collected_by"].label = "Collected by"

    def clean(self):
        data = super().clean()
        ticked = len(data.get("attendees") or [])
        if (data.get("total_attendance") or 0) < ticked:
            self.add_error("total_attendance",
                           f"Total attendance cannot be less than the {ticked} members ticked.")
        return data


ActivityFormSet = inlineformset_factory(
    CellReport, ReportActivity, fields=("name", "time", "handled_by"),
    extra=0, can_delete=False)

PartnershipFormSet = inlineformset_factory(
    CellReport, ReportPartnership, fields=("amount",), extra=0, can_delete=False)

SoulFormSet = inlineformset_factory(
    CellReport, SoulWon,
    fields=("name", "phone", "email", "address", "date_followed_up", "feedback"),
    extra=3, can_delete=True, widgets={"date_followed_up": date_widget()})
