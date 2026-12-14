from django import forms
from django.db.models import Q
from django.utils import timezone

from foundation.models import Enrolment
from people.models import Person

from .models import Baptism


class BaptismForm(forms.ModelForm):
    class Meta:
        model = Baptism
        fields = ["person", "date", "status", "minister", "holy_ghost"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.instance.church = church
        free = Q(baptism_record__isnull=True) & ~Q(status=Person.Status.INACTIVE)
        person = self.fields["person"]
        person.queryset = Person.objects.filter(church=church).filter(free | Q(pk=self.instance.person_id))
        graduates = set(
            Enrolment.objects.filter(batch__church=church, status="graduated")
            .values_list("person_id", flat=True)
        )
        person.label_from_instance = lambda p: (
            f"{p.full_name} (Foundation School graduate)" if p.pk in graduates else p.full_name
        )

    def clean(self):
        data = super().clean()
        date = data.get("date")
        if data.get("status") == Baptism.Status.BAPTISED and date and date > timezone.localdate():
            self.add_error("date", "A completed baptism cannot be dated in the future.")
        return data
