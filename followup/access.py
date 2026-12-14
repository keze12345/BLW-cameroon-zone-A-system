from django.db.models import Q

from core.permissions import is_church_staff
from people.models import Person
from structure.models import Cell, CellMembership, SeniorCell


class FollowAccess:
    """Pastor/secretary: whole church. Cell leader: their cell's people.
    Senior cell leader: everyone under their senior cell."""

    def __init__(self, user):
        self.user = user
        self.church = getattr(user, "church", None)
        self.is_admin = bool(self.church) and is_church_staff(user)
        self.person = Person.objects.filter(user=user).first()
        pid = self.person.id if self.person else None
        self.is_leader = bool(pid) and (
            Cell.objects.filter(leader_id=pid).exists()
            or SeniorCell.objects.filter(leader_id=pid).exists()
        )

    @property
    def allowed(self):
        return bool(self.church) and (self.is_admin or self.is_leader)

    def scope(self, qs):
        qs = qs.filter(church=self.church)
        if self.is_admin:
            return qs
        if not self.person:
            return qs.none()
        pid = self.person.id
        mine = CellMembership.objects.filter(
            Q(cell__leader_id=pid) | Q(cell__senior_cell__leader_id=pid)
        ).values_list("person_id", flat=True)
        return qs.filter(Q(assigned_to_id=pid) | Q(person_id__in=mine))
