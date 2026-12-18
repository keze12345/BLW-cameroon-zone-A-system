from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

STAFF_ROLES = {"pastor", "secretary"}


def is_church_staff(user):
    """Pastors and secretaries (and superusers) attached to a church."""
    return bool(
        user.is_authenticated
        and user.church_id
        and (user.is_superuser or user.role in STAFF_ROLES)
    )


class ChurchStaffRequiredMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not is_church_staff(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class ChurchScopedMixin(ChurchStaffRequiredMixin):
    """Staff only, and every query is limited to the user's own church."""

    def get_queryset(self):
        return super().get_queryset().filter(church=self.request.user.church)


def is_overseer(user):
    """Zonal or group leader: attached to a zone or group, not to one church."""
    return bool(user.is_authenticated and user.church_id and user.role == "overseer")


def visible_churches(user):
    """The local churches this person may look at."""
    from .models import Church
    if not (user.is_authenticated and user.church_id):
        return Church.objects.none()
    if is_overseer(user):
        return user.church.local_churches()
    return Church.objects.filter(pk=user.church_id)


class OverseerRequiredMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not is_overseer(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
