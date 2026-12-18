from django.db import models


class Church(models.Model):
    class Level(models.TextChoices):
        ZONE = "zone", "Zone"
        GROUP = "group", "Group"
        CHURCH = "church", "Local church / campus fellowship"

    RANK = {"zone": 0, "group": 1, "church": 2}

    name = models.CharField(max_length=150, unique=True)
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.CHURCH,
                             help_text="Only local churches hold members, cells and money.")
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

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.parent_id:
            if self.pk and self.parent_id == self.pk:
                raise ValidationError({"parent": "A unit cannot sit under itself."})
            if self.RANK[self.parent.level] >= self.RANK[self.level]:
                raise ValidationError({"parent": "The order is zone, then group, then local church."})
        elif self.level == self.Level.GROUP:
            raise ValidationError({"parent": "A group must belong to a zone."})

    def descendant_ids(self):
        ids, frontier = set(), [self.pk]
        while frontier:
            kids = Church.objects.filter(parent_id__in=frontier).values_list("pk", flat=True)
            frontier = [k for k in kids if k not in ids]
            ids.update(frontier)
        return ids

    def local_churches(self):
        """Every local church at or below this unit. A local church returns itself."""
        return Church.objects.filter(pk__in=self.descendant_ids() | {self.pk}, level=self.Level.CHURCH)

    def __str__(self):
        return self.name
