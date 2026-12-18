from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        PASTOR = "pastor", "Pastor"
        SECRETARY = "secretary", "Church Secretary"
        UNIT_LEADER = "unit_leader", "Unit Leader"
        MEMBER = "member", "Member"
        OVERSEER = "overseer", "Overseer (zone or group)"

    church = models.ForeignKey(
        "core.Church", null=True, blank=True,
        on_delete=models.PROTECT, related_name="users",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
