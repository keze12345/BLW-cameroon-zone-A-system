from django.db.models import Q

from core.permissions import is_church_staff
from people.models import Person
from structure.models import Cell, Department, SeniorCell


class Scope:
    """What a user may see and record in Partnership."""

    def __init__(self, user):
        self.church = user.church if user.is_authenticated else None
        self.is_admin = is_church_staff(user)
        me = Person.objects.filter(user=user, church=self.church)
        self.senior_cells = SeniorCell.objects.filter(church=self.church, leader__in=me)
        self.cells = Cell.objects.filter(
            Q(leader__in=me) | Q(senior_cell__leader__in=me), church=self.church
        ).distinct()
        self.departments = Department.objects.filter(church=self.church, head__in=me)
        self.is_head = (
            self.senior_cells.exists() or self.cells.exists() or self.departments.exists()
        )
        self.allowed = bool(self.church) and (self.is_admin or self.is_head)

    def visible_q(self):
        if self.is_admin:
            return Q()
        return Q(cell__in=self.cells) | Q(department__in=self.departments)

    def editable_q(self):
        q = Q(cell__in=self.cells) | Q(department__in=self.departments)
        if self.is_admin:
            q |= Q(cell__isnull=True, department__isnull=True)
        return q
