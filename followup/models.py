from django.conf import settings
from django.db import models
from django.db.models import Q


class FollowUp(models.Model):
    class Reason(models.TextChoices):
        FIRST_TIMER = "first_timer", "First-timer not returned"
        ABSENT = "absent", "Absent from services"

    class Status(models.TextChoices):
        TODO = "todo", "To contact"
        CALLED = "called", "Called"
        VISITED = "visited", "Visited"
        RETURNED = "returned", "Returned"
        CLOSED = "closed", "Closed"

    OPEN_STATUSES = ("todo", "called", "visited")

    church = models.ForeignKey("core.Church", on_delete=models.CASCADE, related_name="followups")
    person = models.ForeignKey("people.Person", on_delete=models.CASCADE, related_name="followups")
    reason = models.CharField(max_length=20, choices=Reason.choices)
    assigned_to = models.ForeignKey(
        "people.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="followups_assigned"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TODO)
    missed = models.PositiveIntegerField(default=0, help_text="Services missed when opened")
    last_seen = models.DateField(null=True, blank=True)
    opened_on = models.DateField(auto_now_add=True)
    closed_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-opened_on", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["person"],
                condition=Q(status__in=["todo", "called", "visited"]),
                name="one_open_followup_per_person",
            )
        ]

    def __str__(self):
        return f"{self.person} - {self.get_status_display()}"

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES


class FollowUpLog(models.Model):
    class Action(models.TextChoices):
        CALL = "call", "Phone call"
        WHATSAPP = "whatsapp", "WhatsApp"
        VISIT = "visit", "Home visit"
        NOTE = "note", "Note"

    followup = models.ForeignKey(FollowUp, on_delete=models.CASCADE, related_name="logs")
    action = models.CharField(max_length=20, choices=Action.choices, default=Action.CALL)
    note = models.TextField(blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.followup_id} {self.action}"
