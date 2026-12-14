from django.db import models
from django.db.models import Q
from django.utils import timezone


class Baptism(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        BAPTISED = "baptised", "Baptised"

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="baptisms")
    person = models.OneToOneField("people.Person", on_delete=models.CASCADE, related_name="baptism_record")
    date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SCHEDULED)
    minister = models.CharField("Officiating minister", max_length=120, blank=True)
    holy_ghost = models.BooleanField("Baptised in the Holy Ghost", default=False)
    register_number = models.CharField(max_length=20, blank=True, default="", editable=False)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["church", "register_number"],
                                    condition=~Q(register_number=""),
                                    name="unique_baptism_register_number")
        ]

    def _next_register_number(self):
        prefix = f"B-{self.date.year}-"
        taken = Baptism.objects.filter(church_id=self.church_id, register_number__startswith=prefix)
        n = taken.count() + 1
        while taken.filter(register_number=f"{prefix}{n:03d}").exists():
            n += 1
        return f"{prefix}{n:03d}"

    def save(self, *args, **kwargs):
        if self.status == self.Status.BAPTISED and not self.register_number:
            self.register_number = self._next_register_number()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.person} ({self.get_status_display()})"
