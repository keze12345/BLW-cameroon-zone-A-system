from django import forms

from people.models import Person

from .models import Batch, Enrolment


class BatchForm(forms.ModelForm):
    class Meta:
        model = Batch
        fields = ["name", "teacher", "start_date", "total_classes"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        self.church = church
        if not self.instance.pk:
            self.instance.church = church
        teacher = self.fields["teacher"]
        teacher.queryset = Person.objects.filter(church=church).exclude(status=Person.Status.INACTIVE)
        teacher.label_from_instance = lambda person: person.full_name

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        taken = Batch.objects.filter(church=self.church, name__iexact=name).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("A class with this name already exists.")
        return name


class EnrolForm(forms.Form):
    people = forms.ModelMultipleChoiceField(
        queryset=Person.objects.none(), widget=forms.CheckboxSelectMultiple
    )

    def __init__(self, *args, batch, **kwargs):
        super().__init__(*args, **kwargs)
        busy = [Enrolment.Status.ONGOING, Enrolment.Status.GRADUATED]
        field = self.fields["people"]
        field.queryset = (
            Person.objects.filter(church=batch.church)
            .exclude(status=Person.Status.INACTIVE)
            .exclude(foundation_enrolments__status__in=busy)
            .exclude(foundation_enrolments__batch=batch)
        )
        field.label_from_instance = lambda person: person.full_name
