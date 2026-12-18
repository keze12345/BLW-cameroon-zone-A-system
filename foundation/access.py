from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from core.permissions import is_church_staff
from people.models import Person

from .models import Batch, ClassGroup, FoundationSetup


class Access:
    """Church staff and the principal see everything. A teacher sees the students
    of the classes they teach, and nothing else."""

    def __init__(self, user):
        self.church = user.church if user.is_authenticated and user.church_id else None
        self.me = []
        self.is_staff = self.is_principal = self.is_admin = self.is_teacher = self.allowed = False
        if not self.church:
            return
        self.me = list(Person.objects.filter(user=user, church=self.church).values_list("pk", flat=True))
        setup = FoundationSetup.objects.filter(church=self.church).first()
        self.is_staff = is_church_staff(user)
        self.is_principal = bool(setup and setup.principal_id and setup.principal_id in self.me)
        self.is_admin = self.is_staff or self.is_principal
        self.is_teacher = bool(self.me) and ClassGroup.objects.filter(
            batch__church=self.church, teachers__in=self.me).exists()
        self.allowed = self.is_admin or self.is_teacher

    def batches(self):
        if not self.church:
            return Batch.objects.none()
        base = Batch.objects.filter(church=self.church)
        if self.is_admin:
            return base
        mine = ClassGroup.objects.filter(teachers__in=self.me).values("batch_id")
        return base.filter(pk__in=mine)

    def students(self, batch):
        if self.is_admin:
            return batch.enrolments.all()
        return batch.enrolments.filter(group__teachers__in=self.me).distinct()


class FoundationMixin(LoginRequiredMixin):
    admin_only = False

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.access = Access(request.user)
        if not (self.access.is_admin if self.admin_only else self.access.allowed):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
