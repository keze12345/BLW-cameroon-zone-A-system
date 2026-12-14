from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class SeniorCell(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="senior_cells")
    name = models.CharField(max_length=120)
    leader = models.ForeignKey(
        "people.Person", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="led_senior_cells", verbose_name="Senior cell leader",
    )
    description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["church", "name"], name="unique_senior_cell_name_per_church")
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("structure:overview")


class Cell(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="cells")
    senior_cell = models.ForeignKey(
        SeniorCell, null=True, blank=True, on_delete=models.SET_NULL, related_name="cells",
    )
    name = models.CharField(max_length=120)
    leader = models.ForeignKey(
        "people.Person", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="led_cells", verbose_name="Cell leader",
    )
    bible_teacher = models.ForeignKey(
        "people.Person", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="taught_cells", verbose_name="Bible class teacher",
    )
    description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["church", "name"], name="unique_cell_name_per_church")
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("structure:cell_detail", args=[self.pk])


class Department(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="departments")
    name = models.CharField(max_length=120)
    head = models.ForeignKey(
        "people.Person", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="led_departments", verbose_name="Department head",
    )
    description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["church", "name"], name="unique_department_name_per_church")
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("structure:department_detail", args=[self.pk])


class CellMembership(models.Model):
    """A person belongs to at most one cell."""

    person = models.OneToOneField("people.Person", on_delete=models.CASCADE, related_name="cell_membership")
    cell = models.ForeignKey(Cell, on_delete=models.CASCADE, related_name="memberships")
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    added_on = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.person} in {self.cell}"


class DepartmentMembership(models.Model):
    """A person can serve in several departments."""

    class Role(models.TextChoices):
        ASSISTANT = "assistant", "Assistant"
        MEMBER = "member", "Member"

    person = models.ForeignKey("people.Person", on_delete=models.CASCADE, related_name="department_memberships")
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    added_on = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["department", "person"], name="unique_person_per_department")
        ]

    def __str__(self):
        return f"{self.person} in {self.department}"
