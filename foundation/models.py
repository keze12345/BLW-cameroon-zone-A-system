from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Batch(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="foundation_batches")
    name = models.CharField(max_length=120)
    teacher = models.ForeignKey(
        "people.Person", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="foundation_batches_taught",
    )
    start_date = models.DateField(default=timezone.localdate)
    total_classes = models.PositiveSmallIntegerField(default=7, validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["-start_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["church", "name"], name="unique_batch_name_per_church")
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("foundation:detail", args=[self.pk])


class Enrolment(models.Model):
    class Status(models.TextChoices):
        ONGOING = "ongoing", "Ongoing"
        GRADUATED = "graduated", "Graduated"
        DROPPED = "dropped", "Dropped"

    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="enrolments")
    person = models.ForeignKey("people.Person", on_delete=models.CASCADE, related_name="foundation_enrolments")
    classes_attended = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ONGOING)
    graduated_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["person__first_name", "person__last_name"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "person"], name="unique_person_per_batch")
        ]

    def __str__(self):
        return f"{self.person} in {self.batch}"


class ClassSession(models.Model):
    """One numbered class of a batch, with its own title and date."""
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="sessions")
    number = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=120, blank=True)
    date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "number"], name="unique_class_number_per_batch")
        ]

    @property
    def label(self):
        return f"Class {self.number}" + (f": {self.title}" if self.title else "")

    def __str__(self):
        return f"{self.batch}, {self.label}"


class ClassAttendance(models.Model):
    """A row exists only when the person was present."""
    session = models.ForeignKey(ClassSession, on_delete=models.CASCADE, related_name="marks")
    enrolment = models.ForeignKey(Enrolment, on_delete=models.CASCADE, related_name="marks")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "enrolment"], name="one_mark_per_class_person")
        ]
