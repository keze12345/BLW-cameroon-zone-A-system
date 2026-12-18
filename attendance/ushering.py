from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from core.permissions import is_church_staff
from structure.models import Department

from .models import AttendanceSetup


def ushering_department(church):
    """The department chosen by the pastor, else the first one with 'usher' in its name."""
    setup = AttendanceSetup.objects.filter(church=church).select_related("department").first()
    if setup and setup.department_id and setup.department.is_active:
        return setup.department
    return Department.objects.filter(church=church, is_active=True, name__icontains="usher").order_by("id").first()


def is_ushering_head(user):
    if not (user.is_authenticated and user.church_id):
        return False
    dept = ushering_department(user.church)
    return bool(dept and dept.head_id and dept.head.user_id == user.pk)


def can_manage_services(user):
    return bool(is_church_staff(user) or is_ushering_head(user))


def may_check_in(user, service):
    if is_church_staff(user) or is_ushering_head(user):
        return True
    if not service.duties.exists():
        return True
    return service.duties.filter(usher_id=user.pk).exists()


class ServiceManagerMixin(LoginRequiredMixin):
    """Pastor, secretary, or the head of the ushering department."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not can_manage_services(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
