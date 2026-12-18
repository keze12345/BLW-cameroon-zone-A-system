from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


def period_is_closed(church_id, d):
    return Period.objects.filter(
        church_id=church_id, year=d.year, month=d.month, is_closed=True
    ).exists()


class Category(models.Model):
    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="finance_categories")
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    is_active = models.BooleanField(default=True)
    needs_purpose = models.BooleanField(default=False, help_text="Entries in this category must state a purpose (e.g. Special seed).")
    is_partnership = models.BooleanField(default=False, help_text="Entries must choose a partnership arm (local or ministry).")

    class Meta:
        ordering = ["kind", "name"]
        verbose_name_plural = "categories"
        constraints = [models.UniqueConstraint(fields=["church", "kind", "name"], name="finance_unique_category")]

    def __str__(self):
        return f"{self.name} ({self.get_kind_display()})"


class Period(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="finance_periods")
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    is_closed = models.BooleanField(default=False)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-year", "-month"]
        constraints = [models.UniqueConstraint(fields=["church", "year", "month"], name="finance_unique_period")]

    def __str__(self):
        return f"{self.year}-{self.month:02d}"


class Transaction(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Awaiting approval"
        APPROVED = "approved", "Approved"
        VOIDED = "voided", "Voided"

    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        MTN = "mtn_momo", "MTN MoMo"
        ORANGE = "orange_money", "Orange Money"
        BANK = "bank", "Bank"

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="transactions")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="transactions")
    amount = models.PositiveBigIntegerField("Amount (FCFA)", validators=[MinValueValidator(1)])
    date = models.DateField(default=timezone.localdate)
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.CASH)
    reference = models.CharField("Receipt / MoMo reference", max_length=60, blank=True)
    service = models.ForeignKey("attendance.Service", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="+")
    person = models.ForeignKey("people.Person", null=True, blank=True,
                               on_delete=models.PROTECT, related_name="finance_entries",
                               verbose_name="Given by (optional)")
    purpose = models.CharField(max_length=120, blank=True, help_text="Required for special seeds, e.g. Church building, Crusade.")
    note = models.CharField(max_length=255, blank=True)
    count_sheet = models.ForeignKey("finance.CountSheet", null=True, blank=True, editable=False,
                                    on_delete=models.PROTECT, related_name="transactions")
    receipt = models.ImageField(upload_to="receipts/%Y/%m/", blank=True)
    arm = models.ForeignKey("partnership.Arm", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                            verbose_name="Partnership arm")
    cell = models.ForeignKey("structure.Cell", null=True, blank=True, on_delete=models.PROTECT,
                             related_name="finance_entries", verbose_name="Came through cell")
    cell_report = models.ForeignKey("cellreports.CellReport", null=True, blank=True, editable=False,
                                    on_delete=models.SET_NULL, related_name="finance_entries")
    partnership = models.ForeignKey("partnership.Partnership", null=True, blank=True, editable=False,
                                    on_delete=models.SET_NULL, related_name="+")

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False,
                                    on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
                                    on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
                                  on_delete=models.SET_NULL, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.CheckConstraint(name="finance_amount_positive", condition=Q(amount__gt=0)),
            models.CheckConstraint(
                name="finance_void_needs_reason",
                condition=~Q(status="voided") | ~Q(void_reason=""),
                violation_error_message="A voided entry needs a reason.",
            ),
        ]

    @property
    def kind(self):
        return self.category.kind

    @property
    def source(self):
        if self.cell_id or self.cell_report_id:
            return "cell"
        return "count" if self.count_sheet_id else "direct"

    def clean(self):
        self.purpose = (self.purpose or "").strip()
        if self.category_id and self.category.needs_purpose and not self.purpose:
            raise ValidationError({"purpose": "Say what this seed is for."})
        if self.category_id and self.category.church_id != self.church_id:
            raise ValidationError("Category belongs to another church.")
        if self.person_id and self.person.church_id != self.church_id:
            raise ValidationError("Member belongs to another church.")
        if self.cell_id and self.cell.church_id != self.church_id:
            raise ValidationError("Cell belongs to another church.")
        if self.category_id and self.category.is_partnership:
            if not self.arm_id:
                raise ValidationError({"arm": "Choose the partnership arm. It tells us whether this is local or ministry."})
            if not (self.person_id or self.cell_id):
                raise ValidationError("Choose the member or the cell that gave this partnership.")
        elif self.arm_id:
            raise ValidationError({"arm": "Only partnership entries have an arm."})
        if self.date and self.church_id and period_is_closed(self.church_id, self.date):
            raise ValidationError("That month is closed. Record a correction in the current month.")

    def __str__(self):
        return f"{self.date} {self.category.name}: {self.amount}"


class AuditLog(models.Model):
    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="finance_audit")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=30)
    model = models.CharField(max_length=40)
    object_id = models.PositiveBigIntegerField()
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]


class FinanceSetup(models.Model):
    """Which department is the church's finance department."""
    church = models.OneToOneField("core.Church", on_delete=models.CASCADE, related_name="finance_setup")
    department = models.ForeignKey("structure.Department", on_delete=models.PROTECT, related_name="+")

    def __str__(self):
        return f"{self.church}: {self.department}"


class CountSheet(models.Model):
    """The Sunday count: two counters, one total, tied to a service."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    church = models.ForeignKey("core.Church", on_delete=models.PROTECT, related_name="count_sheets")
    service = models.ForeignKey("attendance.Service", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="+")
    date = models.DateField(default=timezone.localdate)
    counter_one = models.CharField("First counter", max_length=80)
    counter_two = models.CharField("Second counter", max_length=80)
    method = models.CharField(max_length=20, choices=Transaction.Method.choices,
                              default=Transaction.Method.CASH)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False,
                                   on_delete=models.SET_NULL, related_name="+")
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
                                  on_delete=models.SET_NULL, related_name="+")
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def total(self):
        return sum(l.amount for l in self.lines.all())

    def __str__(self):
        return f"Count {self.date}"


class CountLine(models.Model):
    sheet = models.ForeignKey(CountSheet, on_delete=models.CASCADE, related_name="lines")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")
    amount = models.PositiveBigIntegerField(validators=[MinValueValidator(1)])
    purpose = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["category__kind", "category__name", "id"]
