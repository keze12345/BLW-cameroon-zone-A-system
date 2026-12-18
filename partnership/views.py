from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, TemplateView, UpdateView

from core.permissions import is_church_staff
from people.models import Person
from structure.models import Cell, CellMembership, Department, DepartmentMembership, SeniorCell

from .access import Scope
from .forms import ArmForm, PartnershipForm
from .models import Arm, Partnership


def add_up(records, key):
    result = {}
    for r in records:
        result[key(r)] = result.get(key(r), 0) + r.amount
    return sorted(result.items(), key=lambda item: -item[1])


def link(kind, pk):
    return reverse("partnership:records", args=[kind, pk])


def bars(rows):
    """rows are (name, total, url); adds a bar width relative to the largest."""
    rows = sorted(rows, key=lambda row: -row[1])
    top = max((row[1] for row in rows), default=0)
    return [{"name": n, "total": t, "url": u, "pct": round(t * 100 / top) if top else 0}
            for n, t, u in rows]


class AccessMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.scope = Scope(request.user)
        if not self.scope.allowed:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class FilteredView(AccessMixin, TemplateView):
    def filtered(self):
        mine = Partnership.objects.filter(self.scope.visible_q(), church=self.scope.church)
        today = timezone.localdate()
        year = self.request.GET.get("year", "")
        year = int(year) if year.isdecimal() and len(year) == 4 else today.year
        arm = self.request.GET.get("arm", "")
        qs = mine.filter(date__year=year)
        if arm.isdecimal():
            qs = qs.filter(arm_id=int(arm))
        records = list(qs.select_related("arm", "person", "cell", "department"))
        editable = set(
            Partnership.objects.filter(self.scope.editable_q(), church=self.scope.church)
            .values_list("pk", flat=True)
        )
        for r in records:
            r.editable = r.pk in editable
        filters = {
            "year": year,
            "years": sorted({d.year for d in mine.dates("date", "year")} | {today.year, year}, reverse=True),
            "arm": arm,
            "arms": Arm.objects.all(),
            "is_admin": self.scope.is_admin,
        }
        return records, filters


class DashboardView(FilteredView):
    template_name = "partnership/summary.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        records, filters = self.filtered()
        scope, today = self.scope, timezone.localdate()
        cells = scope.cells
        departments = scope.departments
        senior_cells = scope.senior_cells
        if scope.is_admin:
            cells = Cell.objects.filter(church=scope.church)
            departments = Department.objects.filter(church=scope.church)
            senior_cells = SeniorCell.objects.filter(church=scope.church)

        by_senior = [(s.name, sum(r.amount for r in records if r.cell_id and r.cell.senior_cell_id == s.pk),
                      link("senior_cell", s.pk)) for s in senior_cells]
        by_cell = [(c.name, sum(r.amount for r in records if r.cell_id == c.pk), link("cell", c.pk))
                   for c in cells]
        by_department = [(d.name, sum(r.amount for r in records if r.department_id == d.pk),
                          link("department", d.pk)) for d in departments]

        people = {r.person_id: r.person.full_name for r in records if r.person_id}
        by_member = [(people[pk], total, link("person", pk))
                     for pk, total in add_up([r for r in records if r.person_id], lambda r: r.person_id)]
        by_month = dict(add_up(records, lambda r: r.date.month))
        top_month = max(by_month.values(), default=0)

        ctx.update(
            filters,
            total=sum(r.amount for r in records),
            this_month=by_month.get(today.month, 0) if filters["year"] == today.year else None,
            givers=len(people),
            local=sum(r.amount for r in records if r.arm.kind == Arm.Kind.LOCAL),
            ministry=sum(r.amount for r in records if r.arm.kind == Arm.Kind.MINISTRY),
            outside=sum(r.amount for r in records if not r.cell_id and not r.department_id),
            months=[
                {"label": name, "total": by_month.get(i, 0),
                 "pct": round(by_month.get(i, 0) * 100 / top_month) if top_month else 0}
                for i, name in enumerate(
                    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)
            ],
            sections=[
                ("By ministry arm", bars([(n, t, "") for n, t in add_up(records, lambda r: r.arm.name)])),
                ("By senior cell", bars(by_senior)),
                ("By cell", bars(by_cell)),
                ("By department", bars(by_department)),
                ("Top 10 members", bars(by_member)[:10]),
            ],
            records=records[:15],
        )
        return ctx


# kind: (model, membership model, record filter, membership filter)
UNITS = {
    "cell": (Cell, CellMembership, "cell", "cell"),
    "department": (Department, DepartmentMembership, "department", "department"),
    "senior_cell": (SeniorCell, CellMembership, "cell__senior_cell", "cell__senior_cell"),
}


class RecordsView(FilteredView):
    template_name = "partnership/records.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        kind, pk, scope = self.kwargs["kind"], self.kwargs["pk"], self.scope
        records, filters = self.filtered()
        members = []

        if kind == "person":
            obj = get_object_or_404(Person, pk=pk, church=scope.church)
            records = [r for r in records if r.person_id == obj.pk]
            if not scope.is_admin and not (
                CellMembership.objects.filter(person=obj, cell__in=scope.cells).exists()
                or DepartmentMembership.objects.filter(person=obj, department__in=scope.departments).exists()
            ):
                raise Http404
        elif kind in UNITS:
            model, membership, record_key, member_key = UNITS[kind]
            allowed = model.objects.filter(church=scope.church)
            if not scope.is_admin:
                own = {"cell": scope.cells, "department": scope.departments,
                       "senior_cell": scope.senior_cells}[kind]
                allowed = allowed.filter(pk__in=own.values("pk"))
            obj = get_object_or_404(allowed, pk=pk)
            ids_here = set(
                Partnership.objects.filter(**{record_key: obj}).values_list("pk", flat=True))
            all_records, records = records, [r for r in records if r.pk in ids_here]
            ids = set(membership.objects.filter(**{member_key: obj}).values_list("person_id", flat=True))
            ids |= {r.person_id for r in records if r.person_id}
            for person in Person.objects.filter(pk__in=ids):
                own_gifts = [r for r in records if r.person_id == person.pk]
                members.append({
                    "name": person.full_name,
                    "url": link("person", person.pk),
                    "arms": add_up(own_gifts, lambda r: r.arm.name),
                    "total": sum(r.amount for r in own_gifts),
                    "individual": sum(r.amount for r in all_records if r.person_id == person.pk
                                      and not r.cell_id and not r.department_id),
                })
            members.sort(key=lambda m: -m["total"])
        else:
            raise Http404

        ctx.update(
            filters,
            kind=kind,
            kind_label=f"this {kind.replace('_', ' ')}",
            obj=obj,
            title=obj.full_name if kind == "person" else obj.name,
            can_record_here=(
                (kind == "cell" and scope.cells.filter(pk=obj.pk).exists())
                or (kind == "department" and scope.departments.filter(pk=obj.pk).exists())
            ),
            records=records,
            members=members,
            arm_totals=add_up(records, lambda r: r.arm.name),
            total=sum(r.amount for r in records),
            group_total=sum(r.amount for r in records if not r.person_id),
        )
        return ctx


class PartnershipFormMixin(AccessMixin):
    model = Partnership
    form_class = PartnershipForm
    template_name = "partnership/form.html"
    success_url = reverse_lazy("partnership:summary")
    heading = "Record partnership"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "scope": self.scope}


class PartnershipCreateView(PartnershipFormMixin, CreateView):
    def get_initial(self):
        return {k: self.request.GET[k] for k in ("person", "cell", "department") if k in self.request.GET}

    def form_valid(self, form):
        form.instance.recorded_by = self.request.user
        return super().form_valid(form)


class PartnershipUpdateView(PartnershipFormMixin, UpdateView):
    heading = "Edit partnership"

    def get_queryset(self):
        return Partnership.objects.filter(self.scope.editable_q(), church=self.scope.church)


class AdminOnlyMixin(AccessMixin):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not (request.user.is_superuser or is_church_staff(request.user)):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class ArmFormMixin(AdminOnlyMixin):
    model = Arm
    form_class = ArmForm
    template_name = "partnership/arms.html"
    success_url = reverse_lazy("partnership:arms")

    def get_context_data(self, **kwargs):
        return super().get_context_data(arms=Arm.objects.all(), **kwargs)


class ArmCreateView(ArmFormMixin, CreateView):
    pass


class ArmUpdateView(ArmFormMixin, UpdateView):
    pass
