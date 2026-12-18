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
