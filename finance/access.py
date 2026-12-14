from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from people.models import Person
from structure.models import DepartmentMembership

from .models import FinanceSetup


def _has_church(user):
    return bool(user.is_authenticated and user.church_id)


def is_pastor(user):
    """Pastor (or superuser). Voids, closes months, reads the audit log."""
    return _has_church(user) and (user.is_superuser or user.role == "pastor")


def is_finance_team(user):
    """Head or member of the church's finance department."""
    if not _has_church(user):
        return False
    setup = FinanceSetup.objects.filter(church_id=user.church_id).select_related("department").first()
    if not setup:
        return False
    me = list(Person.objects.filter(user=user, church_id=user.church_id).values_list("pk", flat=True))
    if not me:
        return False
    return setup.department.head_id in me or DepartmentMembership.objects.filter(
        department=setup.department, person_id__in=me).exists()


def can_approve(user):
    """Pastor or the finance department. Never your own entry (enforced in services)."""
    return is_pastor(user) or is_finance_team(user)


def can_use_finance(user):
    return can_approve(user)


class FinanceRequiredMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not can_use_finance(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return super().get_queryset().filter(church=self.request.user.church)
