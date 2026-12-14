from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView

from accounts.models import User
from core.permissions import ChurchStaffRequiredMixin
from leaders.views import MEMBERSHIPS, LeaderMixin
from partnership.access import Scope
from partnership.forms import HeadLoginForm
from people.models import Person
from structure.models import Cell, CellMembership, Department

from .access import USHERS, is_usher
from .forms import FirstTimerForm, ServiceForm
from .models import Attendance, Badge, Service
from .stats import dashboard


def open_service(church):
    return Service.objects.filter(church=church, is_open=True).first()


def mark(service, person, method, user):
    return Attendance.objects.get_or_create(
        service=service, person=person, defaults={"method": method, "marked_by": user})


def absentee_link(people):
    if not people:
        return ""
    return reverse("messaging:compose") + "?" + urlencode([("person", p.pk) for p in people])


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = "attendance/home.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.scope = Scope(request.user)
        self.usher = is_usher(request.user)
        if not (self.scope.church and (self.scope.is_admin or self.scope.is_head or self.usher)):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.scope.church
        ctx.update(
            current=open_service(church),
            is_admin=self.scope.is_admin,
            can_check_in=self.scope.is_admin or self.usher,
            cells=self.scope.cells,
            departments=self.scope.departments,
        )
        if self.scope.is_admin:
            ctx["services"] = (Service.objects.filter(church=church)
                               .annotate(present=Count("attendances")).order_by("-date", "-id")[:30])
            ctx.setdefault("form", ServiceForm())
            ctx.update(dashboard(church, self.request.GET.get("service", "")))
        return ctx

    def post(self, request, *args, **kwargs):
        if not self.scope.is_admin:
            raise PermissionDenied
        form = ServiceForm(request.POST)
        if form.is_valid():
            form.instance.church = self.scope.church
            try:
                service = Service.objects.create(church=self.scope.church, **form.cleaned_data)
            except IntegrityError:
                messages.warning(request, "That service already exists for this date.")
            else:
                Service.objects.filter(church=self.scope.church).exclude(pk=service.pk).update(is_open=False)
                messages.success(request, f"{service} is open.")
            return redirect("attendance:home")
        return self.render_to_response(self.get_context_data(form=form))


class ToggleServiceView(ChurchStaffRequiredMixin, View):
    def post(self, request, pk):
        service = get_object_or_404(Service, pk=pk, church=request.user.church)
        if not service.is_open:
            Service.objects.filter(church=service.church).update(is_open=False)
        service.is_open = not service.is_open
        service.save(update_fields=["is_open"])
        return redirect("attendance:home")


class DeskMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return self.handle_no_permission()
        if not (user.church_id and (Scope(user).is_admin or is_usher(user))):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class DeskView(DeskMixin, TemplateView):
    template_name = "attendance/desk.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        service = open_service(church)
        q = self.request.GET.get("q", "").strip()
        people = Person.objects.filter(church=church)
        for term in q.split():
            people = people.filter(Q(first_name__icontains=term) | Q(last_name__icontains=term)
                                   | Q(phone__icontains=term))
        present = set(service.attendances.values_list("person_id", flat=True)) if service else set()
        ctx.update(
            service=service, q=q, count=len(present),
            matches=[(p, p.pk in present) for p in people.order_by("first_name")[:20]] if q else [],
            recent=service.attendances.select_related("person")[:10] if service else [],
        )
        ctx.setdefault("form", FirstTimerForm(church=church))
        return ctx

    def post(self, request, *args, **kwargs):
        church = request.user.church
        service = open_service(church)
        if not service:
            messages.warning(request, "No service is open.")
            return redirect("attendance:desk")
        if request.POST.get("action") == "first_timer":
            form = FirstTimerForm(request.POST, church=church)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(form=form))
            form.instance.status = Person.Status.FIRST_TIMER
            form.instance.created_by = request.user
            person = form.save()
        else:
            person_id = request.POST.get("person", "")
            person = get_object_or_404(Person, church=church, pk=person_id if person_id.isdecimal() else 0)
        mark(service, person, Attendance.Method.USHER, request.user)
        messages.success(request, f"{person.full_name} is present.")
        return redirect("attendance:desk")


class ScanView(DeskMixin, TemplateView):
    """Opened by the phone camera. A form posts itself, so a plain link cannot mark anyone."""
    template_name = "attendance/scan.html"

    def badge(self):
        return get_object_or_404(
            Badge.objects.select_related("person"),
            token=self.kwargs["token"], person__church=self.request.user.church)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            person=self.badge().person, service=open_service(self.request.user.church), **kwargs)

    def post(self, request, *args, **kwargs):
        service = open_service(request.user.church)
        if not service:
            return self.render_to_response(self.get_context_data())
        row, created = mark(service, self.badge().person, Attendance.Method.SCAN, request.user)
        return self.render_to_response(self.get_context_data(row=row, created=created))


class RollCallView(LeaderMixin, TemplateView):
    template_name = "attendance/rollcall.html"

    def members(self, kind, unit):
        ids = MEMBERSHIPS[kind].objects.filter(**{kind: unit}).values("person_id")
        return (Person.objects.filter(pk__in=ids).exclude(status=Person.Status.INACTIVE)
                .order_by("first_name", "last_name"))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        kind, unit = self.unit()
        service = open_service(self.scope.church)
        marks = {a.person_id: a for a in service.attendances.all()} if service else {}
        rows = []
        for p in self.members(kind, unit):
            a = marks.get(p.pk)
            locked = bool(a) and (a.method == Attendance.Method.SCAN or a.marked_by_id != self.request.user.pk)
            rows.append({"person": p, "mark": a, "locked": locked})
        ctx.update(
            service=service, unit=unit, rows=rows,
            present=sum(1 for r in rows if r["mark"]),
            absentee_link=absentee_link([r["person"] for r in rows if not r["mark"]]),
        )
        return ctx

    def post(self, request, *args, **kwargs):
        kind, unit = self.unit()
        service = open_service(self.scope.church)
        if not service:
            messages.warning(request, "No service is open.")
        else:
            ticked = set(request.POST.getlist("present"))
            for p in self.members(kind, unit):
                if str(p.pk) in ticked:
                    mark(service, p, Attendance.Method.LEADER, request.user)
                else:
                    service.attendances.filter(
                        person=p, marked_by=request.user).exclude(method=Attendance.Method.SCAN).delete()
            messages.success(request, "Attendance saved.")
        return redirect("attendance:rollcall", kind=kind, pk=unit.pk)


class ReportView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "attendance/report.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        service = get_object_or_404(Service, pk=self.kwargs["pk"], church=church)
        marks = list(service.attendances.select_related("person"))
        present = {a.person_id for a in marks}
        active = (Person.objects.filter(church=church).exclude(status=Person.Status.INACTIVE)
                  .order_by("first_name", "last_name"))

        def group(name, members, subtitle=""):
            members = list(members)
            here = [p for p in members if p.pk in present]
            missing = [p for p in members if p.pk not in present]
            return {"name": name, "subtitle": subtitle, "here": here, "missing": missing,
                    "total": len(members), "pct": round(len(here) * 100 / len(members)) if members else 0,
                    "link": absentee_link(missing)}

        def unit_group(kind, unit, subtitle=""):
            ids = MEMBERSHIPS[kind].objects.filter(**{kind: unit}).values("person_id")
            return group(unit.name, active.filter(pk__in=ids), subtitle)

        cells = (Cell.objects.filter(church=church, is_active=True)
                 .select_related("senior_cell").order_by("senior_cell__name", "name"))
        departments = Department.objects.filter(church=church, is_active=True).order_by("name")
        absent = [p for p in active if p.pk not in present]
        no_cell = active.exclude(pk__in=CellMembership.objects.values("person_id"))
        ctx.update(
            service=service,
            present=len(present),
            absent=absent,
            first_timers=[a.person for a in marks if a.person.status == Person.Status.FIRST_TIMER],
            scanned=sum(1 for a in marks if a.method == Attendance.Method.SCAN),
            sections=[
                ("Cells", [unit_group("cell", c, c.senior_cell.name if c.senior_cell else "") for c in cells]),
                ("Departments", [unit_group("department", d) for d in departments]),
                ("Not in any cell", [group("No cell", no_cell)]),
            ],
            absentee_link=absentee_link(absent[:150]),
        )
        return ctx


class UshersView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "attendance/ushers.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_superuser:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def ushers(self):
        return User.objects.filter(church=self.request.user.church, groups__name=USHERS)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["ushers"] = self.ushers()
        ctx.setdefault("form", HeadLoginForm())
        return ctx

    def post(self, request, *args, **kwargs):
        if request.POST.get("remove", "").isdecimal():
            user = get_object_or_404(self.ushers(), pk=request.POST["remove"])
            user.groups.remove(*user.groups.filter(name=USHERS))
            user.is_active = False
            user.save(update_fields=["is_active"])
            return redirect("attendance:ushers")
        form = HeadLoginForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        user = User.objects.create_user(
            form.cleaned_data["username"], password=form.cleaned_data["password"],
            church=request.user.church, role=User.Role.MEMBER)
        user.groups.add(Group.objects.get_or_create(name=USHERS)[0])
        messages.success(request, f"Usher login {user.username} created.")
        return redirect("attendance:ushers")
