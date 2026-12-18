import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


class Service(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=120, default="Sunday Service")
    date = models.DateField(default=timezone.localdate)
    is_open = models.BooleanField(default=True)

    class Kind(models.TextChoices):
        SUNDAY = "sunday", "Sunday service"
        MIDWEEK = "midweek", "Midweek service (Bible study)"
        PRAYER = "prayer", "Friday prayer meeting"
        SPECIAL = "special", "Special meeting"

    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SUNDAY)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["church", "name", "date"], name="unique_service_per_day")
        ]

    def __str__(self):
        return f"{self.name}, {self.date:%d %b %Y}"


class Attendance(models.Model):
    class Method(models.TextChoices):
        SCAN = "scan", "Scanned"
        USHER = "usher", "Usher"
        LEADER = "leader", "Leader"

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="attendances")
    person = models.ForeignKey("people.Person", on_delete=models.CASCADE, related_name="attendances")
    method = models.CharField(max_length=10, choices=Method.choices)
    marked_at = models.DateTimeField(auto_now_add=True)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                  related_name="+")

    class Meta:
        ordering = ["-marked_at"]
        constraints = [
            models.UniqueConstraint(fields=["service", "person"], name="one_attendance_per_service")
        ]


def new_token():
    return secrets.token_urlsafe(16)


class Badge(models.Model):
    """The random code printed in a member's QR code."""
    person = models.OneToOneField("people.Person", on_delete=models.CASCADE, related_name="badge")
    token = models.CharField(max_length=32, unique=True, default=new_token)


class UsherDuty(models.Model):
    """An usher rostered on for one service."""
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="duties")
    usher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="usher_duties")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["service", "usher"], name="one_duty_per_usher_per_service")]


class AttendanceSetup(models.Model):
    """Which department is the ushering department (its head runs services and the roster)."""
    church = models.OneToOneField("core.Church", on_delete=models.CASCADE, related_name="attendance_setup")
    department = models.ForeignKey("structure.Department", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
