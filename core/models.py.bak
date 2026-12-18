from django.db import models


class Church(models.Model):
    name = models.CharField(max_length=150, unique=True)
    city = models.CharField(max_length=100, blank=True)
    # Empty for now. In the zone stage, local churches will point to their parent.
    parent = models.ForeignKey(
        "self", null=True, blank=True,
        on_delete=models.PROTECT, related_name="children",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "churches"

    def __str__(self):
        return self.name
