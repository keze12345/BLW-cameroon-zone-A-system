from django import forms
from django.db.models import Q

from people.models import Person

from .models import Cell, Department, SeniorCell


class StructureForm(forms.ModelForm):
    person_fields = ()

    def __init__(self, *args, church=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.church = church
        self.fields["name"].widget.attrs["autofocus"] = True
        for name in self.person_fields:
            field = self.fields[name]
            current = getattr(self.instance, f"{name}_id", None)
            people = Person.objects.filter(church=church)
            if current:
                people = people.filter(~Q(status=Person.Status.INACTIVE) | Q(pk=current))
            else:
                people = people.exclude(status=Person.Status.INACTIVE)
            field.queryset = people
            field.label_from_instance = lambda person: person.full_name
            field.empty_label = "Not appointed yet"

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        taken = self._meta.model.objects.filter(church=self.church, name__iexact=name)
        if self.instance.pk:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("This name is already in use.")
        return name


class SeniorCellForm(StructureForm):
    person_fields = ("leader",)

    class Meta:
        model = SeniorCell
        fields = ["name", "leader", "description"]


class CellForm(StructureForm):
    person_fields = ("leader", "bible_teacher")

    class Meta:
        model = Cell
        fields = ["name", "senior_cell", "leader", "bible_teacher", "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        senior = SeniorCell.objects.filter(church=self.church)
        current = self.instance.senior_cell_id
        senior = senior.filter(Q(is_active=True) | Q(pk=current)) if current else senior.filter(is_active=True)
        self.fields["senior_cell"].queryset = senior
        self.fields["senior_cell"].empty_label = "Not under a senior cell yet"


class DepartmentForm(StructureForm):
    person_fields = ("head",)

    class Meta:
        model = Department
        fields = ["name", "head", "description"]
