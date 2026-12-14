from django import forms
from django.db.models import Q

from people.models import Person
from structure.models import Cell, CellMembership, Department, DepartmentMembership, SeniorCell


class ComposeForm(forms.Form):
    title = forms.CharField(max_length=120, label="Subject (only you see this)")
    audience = forms.ChoiceField(label="Send to")
    people = forms.ModelMultipleChoiceField(
        queryset=Person.objects.none(), required=False, widget=forms.CheckboxSelectMultiple)
    body = forms.CharField(max_length=1000, label="Message", widget=forms.Textarea(attrs={"rows": 7}))

    def __init__(self, *args, scope, **kwargs):
        super().__init__(*args, **kwargs)
        self.scope = scope
        church = scope.church
        cells, departments, senior = scope.cells, scope.departments, scope.senior_cells
        people = Person.objects.filter(church=church).exclude(status=Person.Status.INACTIVE)
        if scope.is_admin:
            cells = Cell.objects.filter(church=church)
            departments = Department.objects.filter(church=church)
            senior = SeniorCell.objects.filter(church=church)
        else:
            in_cells = CellMembership.objects.filter(cell__in=scope.cells).values("person_id")
            in_depts = DepartmentMembership.objects.filter(
                department__in=scope.departments).values("person_id")
            people = people.filter(Q(pk__in=in_cells) | Q(pk__in=in_depts))
        self.scope_people = people.order_by("first_name", "last_name")

        choices = [("all", "Whole church" if scope.is_admin else "Everyone I lead")]
        for label, key, units in (("Senior cells", "senior", senior), ("Cells", "cell", cells),
                                  ("Departments", "department", departments)):
            options = [(f"{key}:{u.pk}", u.name) for u in units]
            if options:
                choices.append((label, options))
        if scope.is_admin:
            choices.append(("By status", [(f"status:{v}", l) for v, l in Person.Status.choices
                                          if v != Person.Status.INACTIVE]))
        choices.append(("selected", "Individual people (tick below)"))
        self.fields["audience"].choices = choices
        self.fields["people"].queryset = self.scope_people
        self.fields["people"].label_from_instance = lambda p: p.full_name

    def audience_label(self):
        wanted = self.cleaned_data["audience"]
        for value, label in self.fields["audience"].choices:
            if isinstance(label, list):
                for v, text in label:
                    if v == wanted:
                        return text
            elif value == wanted:
                return label
        return wanted

    def recipients(self):
        kind, _, key = self.cleaned_data["audience"].partition(":")
        people = self.scope_people
        if kind == "selected":
            return self.cleaned_data["people"]
        if kind == "status":
            return people.filter(status=key)
        if kind in ("cell", "senior"):
            lookup = {"cell": "cell_id", "senior": "cell__senior_cell_id"}[kind]
            ids = CellMembership.objects.filter(**{lookup: key}).values("person_id")
            return people.filter(pk__in=ids)
        if kind == "department":
            ids = DepartmentMembership.objects.filter(department_id=key).values("person_id")
            return people.filter(pk__in=ids)
        return people
