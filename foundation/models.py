from django.core.validators import MaxValueValidator, MinValueValidator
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
    total_classes = models.PositiveSmallIntegerField("Number of lessons", default=7, validators=[MinValueValidator(1)])
    pass_mark = models.PositiveSmallIntegerField("Exam pass mark (%)", null=True, blank=True,
                                                 validators=[MaxValueValidator(100)],
                                                 help_text="Leave blank if there is no exam.")
    kind = models.CharField("Type of programme", max_length=20, default="standard", choices=[
        ("standard", "Standard"), ("accelerated", "Accelerated"),
        ("outreach", "Outreach / outside church location")])
    location = models.CharField(max_length=150, blank=True, help_text="For outreach programmes held outside the church.")
    exam_date = models.DateField(null=True, blank=True)
    graduation_date = models.DateField(null=True, blank=True)
    audience = models.CharField("Track", max_length=10, default="adults",
                                choices=[("adults", "Adults"), ("children", "Children's church (ages 8-12)")])

    class Meta:
        ordering = ["-start_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["church", "name"], name="unique_batch_name_per_church")
        ]

    def __str__(self):
        return self.name

    @property
    def suggested_exam_date(self):
        """Exam week follows the last lesson: one week after it is held."""
        import datetime
        return self.start_date + datetime.timedelta(days=7 * self.total_classes)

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
    group = models.ForeignKey("foundation.ClassGroup", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="enrolments")
    teacher = models.ForeignKey("people.Person", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="foundation_students")
    exam_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])
    assessed_on = models.DateField("Post-graduation assessment date", null=True, blank=True)
    assessment_note = models.CharField(max_length=255, blank=True)

    class Source(models.TextChoices):
        UNKNOWN = "", "Not recorded"
        ALTAR_CALL = "altar_call", "Altar call"
        FIRST_TIMER = "first_timer", "First-timer form"
        CELL = "cell", "Cell referral"
        OTHER = "other", "Other"

    source = models.CharField("How they came", max_length=12, choices=Source.choices, blank=True, default="")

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
        return f"Lesson {self.number}" + (f": {self.title}" if self.title else "")

    def __str__(self):
        return f"{self.batch}, {self.label}"


class ClassAttendance(models.Model):
    """A row exists only when the person was present."""
    session = models.ForeignKey(ClassSession, on_delete=models.CASCADE, related_name="marks")
    enrolment = models.ForeignKey(Enrolment, on_delete=models.CASCADE, related_name="marks")
    score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "enrolment"], name="one_mark_per_class_person")
        ]


class FoundationSetup(models.Model):
    """The school's principal. One per church."""
    church = models.OneToOneField("core.Church", on_delete=models.CASCADE, related_name="foundation_setup")
    principal = models.ForeignKey("people.Person", null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")

    def __str__(self):
        return f"{self.church}: principal {self.principal}"


class ClassGroup(models.Model):
    """A class of students within a batch, with one or more teachers."""
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="groups")
    name = models.CharField(max_length=80)
    teachers = models.ManyToManyField("people.Person", blank=True, related_name="foundation_groups_taught")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["batch", "name"], name="unique_group_name_per_batch")]

    def __str__(self):
        return f"{self.batch}, {self.name}"


class Teacher(models.Model):
    """A Foundation School teacher, created by the principal. Classes pick their
    teachers from this list (ClassGroup.teachers)."""
    church = models.ForeignKey("core.Church", on_delete=models.CASCADE, related_name="foundation_teachers")
    person = models.OneToOneField("people.Person", on_delete=models.CASCADE, related_name="foundation_teacher")
    trained_on = models.DateField(null=True, blank=True)
    certified_on = models.DateField(null=True, blank=True)
    certificate_expires = models.DateField(null=True, blank=True)
    approved = models.BooleanField("Approved by the pastor", default=False)

    class Meta:
        ordering = ["person__first_name", "person__last_name"]

    def __str__(self):
        return self.person.full_name
