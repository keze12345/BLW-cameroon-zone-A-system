from django import forms
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q

from accounts.models import User
from people.models import Person
from structure.models import CellMembership, DepartmentMembership

from .models import Arm, Partnership


class ArmForm(forms.ModelForm):
    class Meta:
        model = Arm
        fields = ["name", "kind", "is_active"]


class PartnershipForm(forms.ModelForm):
    class Meta:
        model = Partnership
        fields = ["arm", "person", "cell", "department", "amount", "date", "note"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, scope, **kwargs):
        super().__init__(*args, **kwargs)
        self.scope = scope
        if not self.instance.pk:
            self.instance.church = scope.church
        self.fields["arm"].queryset = Arm.objects.filter(Q(is_active=True) | Q(pk=self.instance.arm_id))

        people = Person.objects.filter(church=scope.church)
        if not scope.is_admin:
            in_cells = CellMembership.objects.filter(cell__in=scope.cells).values("person_id")
            in_depts = DepartmentMembership.objects.filter(department__in=scope.departments).values("person_id")
            people = people.filter(Q(pk__in=in_cells) | Q(pk__in=in_depts))
        person = self.fields["person"]
        person.queryset = people
        person.label_from_instance = lambda p: p.full_name
        if not people.exists():
            person.empty_label = "No members yet. Add them under My Members first."

        for name, units in (("cell", scope.cells), ("department", scope.departments)):
            field = self.fields[name]
            field.queryset = units
            field.label = f"Under {name}"
            if not units.exists():
                field.widget = forms.HiddenInput()

    def clean(self):
        data = super().clean()
        person, cell, department = data.get("person"), data.get("cell"), data.get("department")
        if not self.scope.is_admin and not cell and not department:
            self.add_error(None, "Choose your cell or department.")
        if person and {"person", "cell", "department"} & set(self.changed_data):
            for field, model, unit in (("cell", CellMembership, cell),
                                       ("department", DepartmentMembership, department)):
                if unit and not model.objects.filter(**{field: unit, "person": person}).exists():
                    self.add_error(field, f"{person.full_name} is not a member of this {field}.")
        return data


class HeadLoginForm(forms.Form):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is taken.")
        return username

    def clean_password(self):
        password = self.cleaned_data["password"]
        validate_password(password)
        return password
