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


from django import forms as _forms  # noqa: E402

from .models import Service as _Service  # noqa: E402


class ServiceEditForm(_forms.ModelForm):
    DEFAULT_NAMES = {"sunday": "Sunday Service", "midweek": "Bible Study", "prayer": "Prayer Meeting"}

    class Meta:
        model = _Service
        fields = ["kind", "name", "date", "is_open"]
        labels = {"kind": "Type", "is_open": "Open for check-in"}
        widgets = {"date": _forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, church=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.church = church
        self.fields["kind"].required = False
        self.fields["name"].required = False
        self.fields["name"].help_text = "Leave blank for Sunday, Bible study and prayer. Special meetings need a name."

    def clean_kind(self):
        return self.cleaned_data.get("kind") or "sunday"

    def clean_name(self):
        return " ".join((self.cleaned_data.get("name") or "").split())

    def clean(self):
        data = super().clean()
        kind, name, date = data.get("kind"), data.get("name"), data.get("date")
        if not name and kind:
            if kind == "special":
                self.add_error("name", "Give this special meeting a name.")
            else:
                name = data["name"] = self.DEFAULT_NAMES[kind]
        if name and date:
            taken = _Service.objects.filter(church=self.church, name__iexact=name, date=date)
            if self.instance.pk:
                taken = taken.exclude(pk=self.instance.pk)
            if taken.exists():
                raise _forms.ValidationError("A service with this name already exists on that date.")
        return data
