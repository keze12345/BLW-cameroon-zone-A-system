from django import forms

from accounts.models import User
from people.models import Person

from .models import Batch, Enrolment


class BatchForm(forms.ModelForm):
    class Meta:
        model = Batch
        fields = ["name", "kind", "audience", "location", "start_date", "total_classes", "pass_mark", "exam_date", "graduation_date"]
        widgets = {k: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
                   for k in ("start_date", "exam_date", "graduation_date")}

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        self.church = church
        if not self.instance.pk:
            self.instance.church = church

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        taken = Batch.objects.filter(church=self.church, name__iexact=name).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("A batch with this name already exists.")
        return name

    def clean(self):
        data = super().clean()
        kind, lessons = data.get("kind"), data.get("total_classes")
        start, exam, grad = data.get("start_date"), data.get("exam_date"), data.get("graduation_date")
        if kind == "accelerated" and lessons is not None and lessons < 4:
            self.add_error("total_classes", "An accelerated programme needs at least 4 lessons.")
        if start and exam and exam < start:
            self.add_error("exam_date", "The exam cannot be before the batch starts.")
        if exam and grad and grad < exam:
            self.add_error("graduation_date", "Graduation cannot be before the exam.")
        return data


class EnrolForm(forms.Form):
    group = forms.ModelChoiceField(queryset=None, empty_label="Choose a class", label="Enrol into class")
    people = forms.ModelMultipleChoiceField(
        queryset=Person.objects.none(), widget=forms.CheckboxSelectMultiple, label="Members")

    def __init__(self, *args, batch, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].queryset = batch.groups.all()
        busy = [Enrolment.Status.ONGOING, Enrolment.Status.GRADUATED]
        field = self.fields["people"]
        field.queryset = (
            Person.objects.filter(church=batch.church)
            .exclude(status=Person.Status.INACTIVE)
            .exclude(foundation_enrolments__status__in=busy)
            .exclude(foundation_enrolments__batch=batch)
        )
        field.label_from_instance = lambda person: person.full_name


class PrincipalForm(forms.Form):
    principal = forms.ModelChoiceField(queryset=Person.objects.none(), required=False,
                                       empty_label="No principal appointed", label="Member")
    username = forms.CharField(max_length=150, required=False,
                               help_text="Only needed if this member has no login yet.")
    password = forms.CharField(min_length=6, required=False, widget=forms.PasswordInput(render_value=False),
                               help_text="At least 6 characters. Only needed if this member has no login yet.")

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        f = self.fields["principal"]
        f.queryset = Person.objects.filter(church=church).exclude(status=Person.Status.INACTIVE)
        f.label_from_instance = lambda p: p.full_name

    def clean(self):
        d = super().clean()
        person = d.get("principal")
        if person and not person.user_id:
            username = (d.get("username") or "").strip()
            d["username"] = username
            if not username:
                self.add_error("username", "Choose a username for the new login.")
            elif User.objects.filter(username__iexact=username).exists():
                self.add_error("username", "That username is already taken.")
            if not d.get("password"):
                self.add_error("password", "Choose a password (at least 6 characters).")
        return d


class TeacherForm(forms.Form):
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    phone = forms.CharField(max_length=30, required=False)
    username = forms.CharField(max_length=150)
    password = forms.CharField(min_length=6, widget=forms.PasswordInput(render_value=False))

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is already taken.")
        return username
