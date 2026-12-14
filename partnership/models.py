from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Arm(models.Model):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Partnership(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="partnerships")
    arm = models.ForeignKey(Arm, on_delete=models.PROTECT, related_name="partnerships", verbose_name="Ministry arm")
    person = models.ForeignKey("people.Person", null=True, blank=True, on_delete=models.PROTECT,
                               related_name="partnerships", verbose_name="Member")
    cell = models.ForeignKey("structure.Cell", null=True, blank=True, on_delete=models.PROTECT,
                             related_name="partnerships")
    department = models.ForeignKey("structure.Department", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="partnerships")
    amount = models.PositiveBigIntegerField("Amount (FCFA)", validators=[MinValueValidator(1)])
    date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False,
                                    on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.CheckConstraint(
                name="partnership_valid_giver",
                condition=(
                    (Q(person__isnull=False) | Q(cell__isnull=False) | Q(department__isnull=False))
                    & (Q(cell__isnull=True) | Q(department__isnull=True))
                ),
                violation_error_message=(
                    "Choose a member, a cell or a department. A member can give under "
                    "a cell or a department, not both."
                ),
            )
        ]

    @property
    def giver(self):
        if self.person_id:
            return self.person.full_name
        return (self.cell or self.department).name

    @property
    def given_as(self):
        if not self.person_id:
            return "Cell, as a group" if self.cell_id else "Department, as a group"
        unit = self.cell or self.department
        return f"Under {unit.name}" if unit else "Individual"

    def __str__(self):
        return f"{self.giver}: {self.amount}"
