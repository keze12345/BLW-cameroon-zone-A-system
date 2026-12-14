from django.conf import settings
from django.db import models


class Recognition(models.Model):
    """Awards that data cannot decide: the pastor records the winner."""

    class Category(models.TextChoices):
        SOUL_WINNER = "soul_winner", "Top soul winner in the church"
        MULTIPLYING = "multiplying_cell", "Most growing / multiplying cell"
        RHAPSODY = "rhapsody", "Top Rhapsody of Realities distributor"
        SINGER = "singer", "Best singer / vocalist"
        INSTRUMENTALIST = "instrumentalist", "Best instrumentalist"
        SONGWRITER = "songwriter", "Songwriter of the year"
        CHOIR_MEMBER = "choir_member", "Most committed choir member"
        PILLAR = "pillar", "Special recognition / pillar award"

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="recognitions")
    year = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=30, choices=Category.choices)
    recipient = models.CharField(max_length=150)
    citation = models.CharField(max_length=255, blank=True, help_text="Why they were honoured (optional)")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "recipient"]

    def __str__(self):
        return f"{self.get_category_display()} {self.year}: {self.recipient}"
