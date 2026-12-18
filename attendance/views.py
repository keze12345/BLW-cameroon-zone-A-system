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
from .ushering import ServiceManagerMixin, is_ushering_head, may_check_in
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


class ToggleServiceView(ServiceManagerMixin, View):
    def post(self, request, pk):
        service = get_object_or_404(Service, pk=pk, church=request.user.church)
        if not service.is_open:
            Service.objects.filter(church=service.church).update(is_open=False)
        service.is_open = not service.is_open
        service.save(update_fields=["is_open"])
        if request.POST.get("next") == "services":
            return redirect("attendance:services")
        return redirect("attendance:home")


class DeskMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return self.handle_no_permission()
        if not (user.church_id and (Scope(user).is_admin or is_usher(user) or is_ushering_head(user))):
            raise PermissionDenied
        service = open_service(user.church)
        if service and not (Scope(user).is_admin or may_check_in(user, service)):
            messages.warning(request, f"You are not on duty for {service}. "
                                      "Ask the head of ushering to add you to the roster.")
            return redirect("attendance:home")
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


# ------------------------------------------------ services, ushers and roster tabs
from datetime import timedelta  # noqa: E402

from django.contrib.auth.password_validation import validate_password  # noqa: E402
from django.core.exceptions import ValidationError  # noqa: E402
from django.utils import timezone  # noqa: E402
from django.views.generic import UpdateView  # noqa: E402

from core.permissions import STAFF_ROLES, is_church_staff  # noqa: E402
from foundation.logins import create_login  # noqa: E402

from .forms import ServiceEditForm  # noqa: E402
from .models import AttendanceSetup, UsherDuty  # noqa: E402
from .ushering import ushering_department  # noqa: E402

WEEKDAY = {"sunday": 6, "midweek": 2, "prayer": 4}
DEFAULT_NAME = {"sunday": "Sunday Service", "midweek": "Bible Study", "prayer": "Prayer Meeting"}


def next_weekday(weekday, today=None):
    today = today or timezone.localdate()
    return today + timedelta(days=(weekday - today.weekday()) % 7)


def close_others(service):
    Service.objects.filter(church=service.church).exclude(pk=service.pk).update(is_open=False)


def start_service(church, name, date, kind="sunday"):
    if Service.objects.filter(church=church, name__iexact=name, date=date).exists():
        return None
    service = Service.objects.create(church=church, name=name, date=date, kind=kind, is_open=True)
    close_others(service)
    return service


def usher_users(church):
    return User.objects.filter(church=church, groups__name=USHERS)


def usher_name(user, persons):
    person = persons.get(user.pk)
    return person.full_name if person else (user.get_full_name() or user.username)


def usher_choices(church):
    users = list(usher_users(church).filter(is_active=True).order_by("username"))
    persons = {p.user_id: p for p in Person.objects.filter(user__in=users)}
    return [(u, usher_name(u, persons)) for u in users]


def set_duties(service, church, raw_ids):
    allowed = set(usher_users(church).filter(is_active=True).values_list("pk", flat=True))
    chosen = {int(x) for x in raw_ids if str(x).isdecimal()} & allowed
    service.duties.exclude(usher_id__in=chosen).delete()
    have = set(service.duties.values_list("usher_id", flat=True))
    UsherDuty.objects.bulk_create([UsherDuty(service=service, usher_id=u) for u in chosen - have])
    return len(chosen)


def roster_url(service):
    return f"{reverse('attendance:roster')}?service={service.pk}"


class ServicesView(ServiceManagerMixin, TemplateView):
    template_name = "attendance/services.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        kind = self.request.GET.get("kind", "")
        qs = Service.objects.filter(church=church)
        if kind in Service.Kind.values:
            qs = qs.filter(kind=kind)
        chips = [{"label": "All", "value": "", "count": Service.objects.filter(church=church).count()}]
        for value, label in Service.Kind.choices:
            chips.append({"label": label, "value": value,
                          "count": Service.objects.filter(church=church, kind=value).count()})
        ctx.setdefault("form", ServiceEditForm(
            church=church, initial={"kind": "sunday", "date": next_weekday(6), "is_open": True}))
        ctx.update(
            services=qs.annotate(present=Count("attendances", distinct=True),
                                 duty_count=Count("duties", distinct=True)).order_by("-date", "-id")[:60],
            current=open_service(church),
            chips=chips, flt=kind, ushers=usher_choices(church), active="services",
        )
        return ctx

    def post(self, request, *args, **kwargs):
        church = request.user.church
        if request.POST.get("action") in ("quick", "next_sunday"):
            kind = request.POST.get("kind", "sunday")
            if kind not in WEEKDAY:
                kind = "sunday"
            service = start_service(church, DEFAULT_NAME[kind], next_weekday(WEEKDAY[kind]), kind)
            if not service:
                messages.warning(request, "That service already exists for this date.")
                return redirect("attendance:services")
            messages.success(request, f"{service} is open. Now choose who takes attendance.")
            return redirect(roster_url(service))
        form = ServiceEditForm(request.POST, church=church)
        if form.is_valid():
            service = form.save(commit=False)
            service.church = church
            service.save()
            if service.is_open:
                close_others(service)
            set_duties(service, church, request.POST.getlist("usher"))
            messages.success(request, f"{service} was added.")
            return redirect("attendance:services")
        return self.render_to_response(self.get_context_data(form=form))


class ServiceUpdateView(ServiceManagerMixin, UpdateView):
    model = Service
    form_class = ServiceEditForm
    template_name = "attendance/service_form.html"

    def get_queryset(self):
        return Service.objects.filter(church=self.request.user.church)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["church"] = self.request.user.church
        return kwargs

    def form_valid(self, form):
        service = form.save()
        if service.is_open:
            close_others(service)
        messages.success(self.request, f"{service} was updated.")
        return redirect("attendance:services")


class ServiceDeleteView(ServiceManagerMixin, TemplateView):
    template_name = "attendance/service_delete.html"

    def service(self):
        return get_object_or_404(Service, pk=self.kwargs["pk"], church=self.request.user.church)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        service = self.service()
        ctx.update(service=service, present=service.attendances.count(), active="services")
        return ctx

    def post(self, request, *args, **kwargs):
        service = self.service()
        if request.POST.get("confirm") != "on":
            messages.warning(request, "Tick the box to confirm the deletion.")
            return redirect(request.path)
        label = str(service)
        service.delete()
        messages.success(request, f"{label} was deleted.")
        return redirect("attendance:services")


class UshersView(ServiceManagerMixin, TemplateView):
    template_name = "attendance/ushers.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        staff = is_church_staff(self.request.user)
        dept = ushering_department(church)
        users = list(usher_users(church).annotate(duties=Count("usher_duties")).order_by("-is_active", "username"))
        persons = {p.user_id: p for p in Person.objects.filter(user__in=users)}
        ids = {u.pk for u in users}
        if staff:
            pool = Person.objects.filter(church=church)
        elif dept:
            pool = Person.objects.filter(church=church, department_memberships__department=dept).distinct()
        else:
            pool = Person.objects.none()
        ctx.update(
            rows=[{"user": u, "name": usher_name(u, persons), "linked": u.pk in persons,
                   "protected": u.is_superuser or u.role in STAFF_ROLES} for u in users],
            candidates=pool.exclude(status=Person.Status.INACTIVE).exclude(user_id__in=ids)
                           .order_by("first_name", "last_name"),
            is_staff=staff, department=dept,
            departments=Department.objects.filter(church=church, is_active=True).order_by("name"),
            active="ushers",
        )
        return ctx

    def post(self, request, *args, **kwargs):
        church = request.user.church
        staff = is_church_staff(request.user)
        action = request.POST.get("action", "")
        uid = request.POST.get("user", "")
        if request.POST.get("remove", "").isdecimal():
            action, uid = "remove", request.POST["remove"]

        if action == "set_department":
            if not staff:
                raise PermissionDenied
            did = request.POST.get("department", "")
            dept = Department.objects.filter(church=church, is_active=True, pk=did).first() if did.isdecimal() else None
            AttendanceSetup.objects.update_or_create(church=church, defaults={"department": dept})
            messages.success(request, f"Ushering department set to {dept.name}." if dept else "Ushering department cleared.")
            return redirect("attendance:ushers")

        if action in ("disable", "enable", "remove", "reset"):
            target = get_object_or_404(usher_users(church), pk=uid if uid.isdecimal() else 0)
            if target.is_superuser or target.role in STAFF_ROLES:
                messages.error(request, "That login belongs to church staff and is managed elsewhere.")
                return redirect("attendance:ushers")
            if action == "disable":
                target.is_active = False
                target.save(update_fields=["is_active"])
                messages.success(request, f"{target.username} was disabled.")
            elif action == "enable":
                target.is_active = True
                target.save(update_fields=["is_active"])
                messages.success(request, f"{target.username} was enabled.")
            elif action == "remove":
                target.groups.remove(*target.groups.filter(name=USHERS))
                if not Person.objects.filter(user=target).exists() and target.role == User.Role.MEMBER:
                    target.is_active = False
                    target.save(update_fields=["is_active"])
                messages.success(request, f"{target.username} is no longer an usher.")
            else:
                password = request.POST.get("password", "")
                try:
                    validate_password(password, target)
                except ValidationError as error:
                    messages.error(request, " ".join(error.messages))
                else:
                    target.set_password(password)
                    target.save(update_fields=["password"])
                    messages.success(request, f"New password set for {target.username}.")
            return redirect("attendance:ushers")

        if "person" in request.POST:
            pid = request.POST.get("person", "")
            person = get_object_or_404(Person, church=church, pk=pid if pid.isdecimal() else 0)
            if not staff:
                dept = ushering_department(church)
                if not (dept and person.department_memberships.filter(department=dept).exists()):
                    messages.error(request, "Only members of the ushering department can be appointed.")
                    return redirect("attendance:ushers")
            if person.user_id:
                user = person.user
                if not user.is_active:
                    messages.error(request, f"{person.full_name} has a disabled login.")
                    return redirect("attendance:ushers")
            else:
                username = request.POST.get("username", "").strip()
                password = request.POST.get("password", "")
                problem = ""
                if not username:
                    problem = "Choose a username."
                elif User.objects.filter(username__iexact=username).exists():
                    problem = "That username is already taken."
                else:
                    try:
                        validate_password(password)
                    except ValidationError as error:
                        problem = " ".join(error.messages)
                if problem:
                    messages.error(request, problem)
                    return redirect("attendance:ushers")
                user = create_login(person, username, password)
            if user.church_id != church.pk:
                user.church = church
                user.save(update_fields=["church"])
            user.groups.add(Group.objects.get_or_create(name=USHERS)[0])
            messages.success(request, f"{person.full_name} is now an usher.")
            return redirect("attendance:ushers")

        form = HeadLoginForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        user = User.objects.create_user(
            form.cleaned_data["username"], password=form.cleaned_data["password"],
            church=church, role=User.Role.MEMBER)
        user.groups.add(Group.objects.get_or_create(name=USHERS)[0])
        messages.success(request, f"Usher login {user.username} created.")
        return redirect("attendance:ushers")


class RosterView(ServiceManagerMixin, TemplateView):
    template_name = "attendance/roster.html"

    def current_service(self):
        services = Service.objects.filter(church=self.request.user.church)
        pk = self.request.POST.get("service") or self.request.GET.get("service") or ""
        if pk.isdecimal():
            return services.filter(pk=pk).first()
        return services.filter(is_open=True).first() or services.first()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        service = self.current_service()
        on_duty = set(service.duties.values_list("usher_id", flat=True)) if service else set()
        ctx.update(
            service=service,
            services=Service.objects.filter(church=church)[:20],
            rows=[{"user": u, "name": name, "on": u.pk in on_duty} for u, name in usher_choices(church)],
            active="roster",
        )
        return ctx

    def post(self, request, *args, **kwargs):
        service = self.current_service()
        if not service:
            messages.warning(request, "Create a service first.")
            return redirect("attendance:roster")
        set_duties(service, request.user.church, request.POST.getlist("usher"))
        messages.success(request, f"Roster saved for {service}.")
        return redirect(roster_url(service))


# ------------------------------------------------ live scanner (camera or hardware scanner)
import re  # noqa: E402

from django.http import JsonResponse  # noqa: E402

TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")


def extract_token(raw):
    """Accept a bare token or the full /attendance/scan/<token>/ link printed in the QR."""
    raw = (raw or "").strip()
    if "/" in raw:
        parts = [p for p in raw.split("?")[0].split("#")[0].split("/") if p]
        raw = parts[-1] if parts else ""
    return raw if TOKEN_RE.fullmatch(raw) else ""


class ScanPageView(DeskMixin, TemplateView):
    template_name = "attendance/scan_live.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        service = open_service(self.request.user.church)
        ctx.update(service=service, count=service.attendances.count() if service else 0)
        return ctx


class ScanMarkView(View):
    """JSON endpoint for the scan page. POST code=<token or link>."""

    def post(self, request):
        user = request.user
        if not user.is_authenticated:
            return JsonResponse({"status": "login", "message": "Please log in again."}, status=401)
        scope = Scope(user)
        if not (user.church_id and (scope.is_admin or is_usher(user) or is_ushering_head(user))):
            return JsonResponse({"status": "denied", "message": "Not allowed."}, status=403)
        service = open_service(user.church)
        if not service:
            return JsonResponse({"status": "closed", "message": "No service is open."})
        if not (scope.is_admin or may_check_in(user, service)):
            return JsonResponse({"status": "denied", "message": "You are not on duty for this service."}, status=403)
        token = extract_token(request.POST.get("code"))
        badge = (Badge.objects.select_related("person")
                 .filter(token=token, person__church=user.church).first()) if token else None
        if not badge:
            return JsonResponse({"status": "unknown", "message": "Code not recognised. Register them at the desk."})
        row, created = mark(service, badge.person, Attendance.Method.SCAN, user)
        return JsonResponse({
            "status": "marked" if created else "already",
            "name": badge.person.full_name,
            "time": row.marked_at.astimezone().strftime("%H:%M"),
            "count": service.attendances.count(),
        })

    def get(self, request):
        return JsonResponse({"status": "error", "message": "POST only."}, status=405)
