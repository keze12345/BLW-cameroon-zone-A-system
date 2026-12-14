from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

DEFAULT_ACTIVITIES = [
    "Prayers", "Praise/Worship", "Testimonies", "Special presentation", "ROR",
    "Bible study/Topic", "Planning", "Prayers (closing)", "Offerings", "Announcements",
]


class CellProfile(models.Model):
    """Details printed at the top of the monthly cell report."""
    cell = models.OneToOneField("structure.Cell", on_delete=models.CASCADE, related_name="profile")
    number = models.CharField("Cell number", max_length=20, blank=True)
    cell_type = models.CharField("Type of cell", max_length=60, blank=True)
    venue = models.CharField("Cell venue", max_length=200, blank=True)
    date_pioneered = models.DateField(null=True, blank=True)
    date_born_in_blw = models.DateField("Date born in BLW", null=True, blank=True)
    bsct_count = models.PositiveIntegerField("Number of BSCT", default=0)

    def __str__(self):
        return f"Profile of {self.cell}"


class CellReport(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Awaiting approval"
        REVIEWED = "reviewed", "Approved"  # approved by the senior cell leader

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="cell_reports")
    cell = models.ForeignKey("structure.Cell", on_delete=models.PROTECT, related_name="reports")
    date = models.DateField(default=timezone.localdate)
    meeting_type = models.CharField("Type of meeting", max_length=60, default="Cell meeting")
    duration = models.CharField(max_length=40, blank=True, help_text="For example 1 hour 30 minutes")

    # Numbers
    attendees = models.ManyToManyField("people.Person", blank=True, related_name="cell_reports_attended")
    total_attendance = models.PositiveIntegerField(default=0)
    first_timers = models.PositiveIntegerField("Number of first-timers", default=0)
    saved = models.PositiveIntegerField("Number saved", default=0)
    filled_with_holy_ghost = models.PositiveIntegerField("Number filled with the Holy Ghost", default=0)

    # Finance (FCFA)
    offerings = models.PositiveBigIntegerField(default=0)
    tithes = models.PositiveBigIntegerField(default=0)
    thanksgiving = models.PositiveBigIntegerField(default=0)
    seed = models.PositiveBigIntegerField(default=0)
    first_fruit = models.PositiveBigIntegerField(default=0)
    finance_date_submitted = models.DateField(null=True, blank=True)
    finance_collected_by = models.CharField(max_length=120, blank=True)

    # Partnership (amounts by arm are in ReportPartnership)
    number_of_partners = models.PositiveIntegerField(default=0)
    partnership_date_submitted = models.DateField(null=True, blank=True)
    partnership_collected_by = models.CharField(max_length=120, blank=True)

    # Writing
    testimonies = models.TextField(blank=True)
    plans = models.TextField("Summary of plans for the month", blank=True)
    challenges = models.TextField("Challenges encountered", blank=True)
    brethren_in_activity_department = models.PositiveIntegerField(
        "Brethren in an activity department in the fellowship", default=0)
    brethren_with_responsibility = models.PositiveIntegerField(
        "Brethren with responsibility in the cell", default=0)

    # Workflow
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    pastor_remark = models.TextField("Pastor's remark", blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["cell", "date", "meeting_type"],
                                    name="one_report_per_cell_meeting"),
        ]

    def __str__(self):
        return f"{self.cell} · {self.date:%d %b %Y}"

    def get_absolute_url(self):
        return reverse("cellreports:detail", args=[self.pk])

    @property
    def total_offering(self):
        return self.offerings + self.tithes + self.thanksgiving + self.seed + self.first_fruit

    @property
    def open_for_edit(self):
        """The cell leader may change a report until the senior cell leader approves it."""
        return self.status in (self.Status.DRAFT, self.Status.SUBMITTED)


class ReportActivity(models.Model):
    report = models.ForeignKey(CellReport, on_delete=models.CASCADE, related_name="activities")
    order = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=80)
    time = models.CharField(max_length=40, blank=True)
    handled_by = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["order", "id"]


class ReportPartnership(models.Model):
    report = models.ForeignKey(CellReport, on_delete=models.CASCADE, related_name="partnerships")
    arm = models.ForeignKey("partnership.Arm", on_delete=models.PROTECT, related_name="+")
    amount = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ["arm__name"]
        constraints = [
            models.UniqueConstraint(fields=["report", "arm"], name="one_amount_per_arm_per_report")
        ]


class SoulWon(models.Model):
    report = models.ForeignKey(CellReport, on_delete=models.CASCADE, related_name="souls")
    name = models.CharField("Name of soul won", max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField("Residential address", max_length=255, blank=True)
    date_followed_up = models.DateField(null=True, blank=True)
    feedback = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "souls won"

    def __str__(self):
        return self.name
