import re

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

phone_validator = RegexValidator(
    r"^\+?[0-9][0-9 \-]{6,19}$",
    "Enter a valid phone number, for example 677 123 456 or +237 677 123 456.",
)


def intl_digits(raw):
    """Turn a phone number into international digits (no plus sign)."""
    raw = (raw or "").strip()
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    if raw.startswith("+"):
        return digits
    if digits.startswith("00"):
        return digits[2:]
    code = settings.DEFAULT_COUNTRY_CODE
    if digits.startswith(code) and len(digits) >= 11:
        return digits
    return code + digits.lstrip("0")


def photo_path(instance, filename):
    return f"people/photos/{timezone.now():%Y}/{filename}"


class Person(models.Model):
    class Status(models.TextChoices):
        FIRST_TIMER = "first_timer", "First-timer"
        NEW_CONVERT = "new_convert", "New convert"
        MEMBER = "member", "Member"
        WORKER = "worker", "Worker"
        INACTIVE = "inactive", "Inactive"

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"

    class Marital(models.TextChoices):
        SINGLE = "single", "Single"
        MARRIED = "married", "Married"
        WIDOWED = "widowed", "Widowed"
        DIVORCED = "divorced", "Divorced"

    class Source(models.TextChoices):
        INVITED = "invited", "Invited by someone"
        WALK_IN = "walk_in", "Walked in"
        OUTREACH = "outreach", "Outreach or evangelism"
        ONLINE = "online", "Online"
        OTHER = "other", "Other"

    FLOW = ["first_timer", "new_convert", "member", "worker"]

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="people")
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="person",
    )

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True)
    date_of_birth = models.DateField("Date of birth", null=True, blank=True)
    marital_status = models.CharField(max_length=10, choices=Marital.choices, blank=True)
    occupation = models.CharField(max_length=120, blank=True)

    phone = models.CharField(max_length=30, blank=True, validators=[phone_validator])
    whatsapp = models.CharField("WhatsApp number", max_length=30, blank=True, validators=[phone_validator])
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    photo = models.ImageField(upload_to=photo_path, blank=True)

    status = models.CharField("Stage", max_length=20, choices=Status.choices,
                              default=Status.FIRST_TIMER, db_index=True)
    joined_on = models.DateField("Date joined", default=timezone.localdate)
    source = models.CharField("How did they come?", max_length=20, choices=Source.choices, blank=True)
    invited_by = models.CharField("Invited by", max_length=150, blank=True)
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name_plural = "people"
        indexes = [models.Index(fields=["church", "status"])]

    def __str__(self):
        return self.full_name

    def get_absolute_url(self):
        return reverse("people:detail", args=[self.pk])

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def initials(self):
        return (self.first_name[:1] + self.last_name[:1]).upper() or "?"

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        dob = self.date_of_birth
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    @property
    def tel_link(self):
        digits = intl_digits(self.phone)
        return f"tel:+{digits}" if digits else ""

    @property
    def whatsapp_link(self):
        digits = intl_digits(self.whatsapp or self.phone)
        return f"https://wa.me/{digits}" if digits else ""

    @property
    def next_status(self):
        try:
            return self.FLOW[self.FLOW.index(self.status) + 1]
        except (ValueError, IndexError):
            return None

    @property
    def next_status_label(self):
        return self.Status(self.next_status).label if self.next_status else ""

    @property
    def journey(self):
        try:
            current = self.FLOW.index(self.status)
        except ValueError:
            current = -1
        steps = []
        for index, value in enumerate(self.FLOW):
            state = "done" if index < current else "current" if index == current else "todo"
            steps.append({"label": self.Status(value).label, "state": state})
        return steps
