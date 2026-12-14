from django import forms

from people.models import Person


class MemberForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = ["first_name", "last_name", "gender", "phone", "whatsapp", "email", "address"]

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        self.church = church
        if not self.instance.pk:
            self.instance.church = church

    def clean(self):
        data = super().clean()
        same = Person.objects.filter(
            church=self.church,
            first_name__iexact=data.get("first_name", ""),
            last_name__iexact=data.get("last_name", ""),
        ).exclude(pk=self.instance.pk)
        if same.exists():
            raise forms.ValidationError(
                "This person is already registered. Add them from the existing people list, "
                "or ask the church office if they belong to another cell."
            )
        return data
