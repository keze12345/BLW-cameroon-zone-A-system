from functools import cached_property

from django.db.models import Q

from core.permissions import is_church_staff
from people.models import Person
from structure.models import Cell, SeniorCell

from .models import CellReport


def can_approve(user, report):
    """The senior cell leader approves. The admin steps in only when the cell has no
    senior cell leader with a login. Nobody approves their own cell's report."""
    if not user.is_authenticated:
        return False
    cell = report.cell
    if cell.leader and cell.leader.user_id == user.pk:
        return False
    senior = cell.senior_cell
    head = senior.leader if senior else None
    if head and head.user_id:
        return head.user_id == user.pk
    return is_church_staff(user)


class ReportAccess:
    """Which cells a user may see in Cell Reports, and what they may do to a report."""

    def __init__(self, user):
        self.user = user
        self.church = user.church if user.church_id else None
        self.is_admin = bool(self.church) and is_church_staff(user)
        if not self.church:
            empty = Cell.objects.none()
            self.senior_cells = SeniorCell.objects.none()
            self.led = self.supervised = self.visible = empty
            return
        me = Person.objects.filter(user=user, church=self.church)
        cells = Cell.objects.filter(church=self.church, is_active=True)
        self.senior_cells = SeniorCell.objects.filter(church=self.church, leader__in=me, is_active=True)
        self.led = cells.filter(leader__in=me)
        self.supervised = cells.filter(senior_cell__in=self.senior_cells)
        self.visible = cells if self.is_admin else cells.filter(
            Q(leader__in=me) | Q(senior_cell__in=self.senior_cells))

    @cached_property
    def led_ids(self):
        return set(self.led.values_list("pk", flat=True))

    @cached_property
    def supervised_ids(self):
        return set(self.supervised.values_list("pk", flat=True))

    @cached_property
    def allowed(self):
        return self.is_admin or bool(self.led_ids) or self.senior_cells.exists()

    @cached_property
    def role(self):
        if self.is_admin:
            return "admin"
        return "senior" if self.senior_cells.exists() else "cell"

    def can_view(self, report):
        if self.is_admin or report.cell_id in self.led_ids:
            return True
        return report.cell_id in self.supervised_ids and report.status != CellReport.Status.DRAFT

    def can_edit(self, report):
        return report.cell_id in self.led_ids and report.open_for_edit


def can_use_reports(user):
    return user.is_authenticated and ReportAccess(user).allowed
