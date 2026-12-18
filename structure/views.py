from django.contrib import messages
from django.db.models import Count, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, TemplateView, UpdateView

from core.permissions import ChurchScopedMixin, ChurchStaffRequiredMixin

from .forms import CellForm, DepartmentForm, SeniorCellForm
from .models import Cell, Department, SeniorCell

KINDS = {"senior-cell": SeniorCell, "cell": Cell, "department": Department}


class OverviewView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "structure/overview.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        cells = (
            Cell.objects.filter(church=church, is_active=True)
            .select_related("leader", "bible_teacher")
            .annotate(member_count=Count("memberships"))
        )
        senior_cells = list(
            SeniorCell.objects.filter(church=church, is_active=True)
            .select_related("leader")
            .prefetch_related(Prefetch("cells", queryset=cells, to_attr="active_cells"))
        )
        loose_cells = list(cells.filter(Q(senior_cell__isnull=True) | Q(senior_cell__is_active=False)))
        departments = list(
            Department.objects.filter(church=church, is_active=True)
            .select_related("head")
            .annotate(member_count=Count("memberships"))
        )
        archived_total = (
            SeniorCell.objects.filter(church=church, is_active=False).count()
            + Cell.objects.filter(church=church, is_active=False).count()
            + Department.objects.filter(church=church, is_active=False).count()
        )
        ctx.update(
            senior_cells=senior_cells,
            loose_cells=loose_cells,
            departments=departments,
            cell_total=cells.count(),
            archived_total=archived_total,
        )
        return ctx


class ArchivedView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "structure/archived.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        ctx["senior_cells"] = SeniorCell.objects.filter(church=church, is_active=False)
        ctx["cells"] = Cell.objects.filter(church=church, is_active=False).select_related("senior_cell")
        ctx["departments"] = Department.objects.filter(church=church, is_active=False)
        return ctx


class StructureCreateView(ChurchStaffRequiredMixin, CreateView):
    template_name = "structure/form.html"
    label = ""
    hint = ""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["church"] = self.request.user.church
        return kwargs

    def form_valid(self, form):
        form.instance.church = self.request.user.church
        response = super().form_valid(form)
        messages.success(self.request, f"{self.label.capitalize()} “{self.object.name}” was created.")
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(
            heading=f"New {self.label}",
            cancel_url=reverse("structure:overview"),
            submit_label=f"Create {self.label}",
            hint=self.hint,
        )
        return ctx


class StructureUpdateView(ChurchScopedMixin, UpdateView):
    template_name = "structure/form.html"
    label = ""
    hint = ""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["church"] = self.request.user.church
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"“{self.object.name}” was updated.")
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(
            heading=f"Edit {self.label}",
            cancel_url=self.object.get_absolute_url(),
            submit_label="Save changes",
            hint=self.hint,
        )
        return ctx


class SeniorCellCreateView(StructureCreateView):
    model, form_class, label = SeniorCell, SeniorCellForm, "senior cell"
    hint = "Cells are placed under a senior cell when you create or edit the cell."


class SeniorCellUpdateView(StructureUpdateView):
    model, form_class, label = SeniorCell, SeniorCellForm, "senior cell"


class CellCreateView(StructureCreateView):
    model, form_class, label = Cell, CellForm, "cell"
    hint = "Members are added later by the cell leader."


class CellUpdateView(StructureUpdateView):
    model, form_class, label = Cell, CellForm, "cell"


class DepartmentCreateView(StructureCreateView):
    model, form_class, label = Department, DepartmentForm, "department"
    hint = "Members are added later by the department head."


class DepartmentUpdateView(StructureUpdateView):
    model, form_class, label = Department, DepartmentForm, "department"


class CellDetailView(ChurchScopedMixin, DetailView):
    model = Cell
    template_name = "structure/cell_detail.html"

    def get_queryset(self):
        return super().get_queryset().select_related("senior_cell", "leader", "bible_teacher")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["memberships"] = self.object.memberships.select_related("person").order_by(
            "person__last_name", "person__first_name"
        )
        return ctx


class DepartmentDetailView(ChurchScopedMixin, DetailView):
    model = Department
    template_name = "structure/department_detail.html"

    def get_queryset(self):
        return super().get_queryset().select_related("head")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["memberships"] = self.object.memberships.select_related("person").order_by(
            "person__last_name", "person__first_name"
        )
        return ctx


class ArchiveToggleView(ChurchStaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, kind, pk):
        model = KINDS.get(kind)
        if model is None:
            raise Http404
        obj = get_object_or_404(model, pk=pk, church=request.user.church)
        obj.is_active = not obj.is_active
        obj.save(update_fields=["is_active"])
        verb = "restored" if obj.is_active else "archived"
        messages.success(request, f"“{obj.name}” was {verb}.")
        target = "structure:archived" if request.POST.get("next") == "archived" else "structure:overview"
        return redirect(target)


class DepartmentsView(OverviewView):
    template_name = "structure/departments.html"


# ---------------------------------------------------------------- tabs
from people.models import Person  # noqa: E402

ASSIGN = {
    "cells": {"model": Cell, "title": "Assign cell leaders",
              "fields": [("leader", "Cell leader"), ("bible_teacher", "Bible teacher")]},
    "senior-cells": {"model": SeniorCell, "title": "Assign senior cell leaders",
                     "fields": [("leader", "Senior cell leader")]},
    "departments": {"model": Department, "title": "Assign department heads",
                    "fields": [("head", "Department head")]},
}


class SeniorCellsView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "structure/senior_cells.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["senior_cells"] = (
            SeniorCell.objects.filter(church=self.request.user.church, is_active=True)
            .select_related("leader")
            .annotate(cell_count=Count("cells", filter=Q(cells__is_active=True)))
            .order_by("name")
        )
        ctx["active"] = "senior"
        return ctx


class CellsView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "structure/cells.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        base = Cell.objects.filter(church=church, is_active=True)
        flt = self.request.GET.get("filter", "")
        cells = (
            base.select_related("senior_cell", "leader", "bible_teacher")
            .annotate(member_count=Count("memberships"))
            .order_by("senior_cell__name", "name")
        )
        if flt == "noleader":
            cells = cells.filter(leader__isnull=True)
        elif flt == "loose":
            cells = cells.filter(senior_cell__isnull=True)
        elif flt.isdigit():
            cells = cells.filter(senior_cell_id=int(flt))
        chips = [
            {"label": "All cells", "value": "", "count": base.count()},
            {"label": "No leader", "value": "noleader", "count": base.filter(leader__isnull=True).count()},
            {"label": "No senior cell", "value": "loose", "count": base.filter(senior_cell__isnull=True).count()},
        ]
        for sc in SeniorCell.objects.filter(church=church, is_active=True).order_by("name"):
            chips.append({"label": sc.name, "value": str(sc.pk), "count": base.filter(senior_cell=sc).count()})
        ctx.update(cells=cells, chips=chips, flt=flt, active="cells")
        return ctx


class LeadersView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "structure/leaders.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        act = {"is_active": True}
        people = (
            Person.objects.filter(church=church)
            .filter(
                Q(led_cells__is_active=True) | Q(led_senior_cells__is_active=True)
                | Q(taught_cells__is_active=True) | Q(led_departments__is_active=True)
            )
            .distinct()
            .select_related("user")
            .prefetch_related(
                Prefetch("led_senior_cells", queryset=SeniorCell.objects.filter(**act)),
                Prefetch("led_cells", queryset=Cell.objects.filter(**act)),
                Prefetch("taught_cells", queryset=Cell.objects.filter(**act)),
                Prefetch("led_departments", queryset=Department.objects.filter(**act)),
            )
            .order_by("last_name", "first_name")
        )
        ctx.update(
            people=people,
            cells_without_leader=Cell.objects.filter(church=church, is_active=True, leader__isnull=True).count(),
            active="leaders",
        )
        return ctx


class AssignView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "structure/assign.html"

    def config(self):
        cfg = ASSIGN.get(self.kwargs["kind"])
        if cfg is None:
            raise Http404
        return cfg

    def rows(self, cfg):
        qs = cfg["model"].objects.filter(church=self.request.user.church, is_active=True)
        if cfg["model"] is Cell:
            return list(qs.select_related("senior_cell").order_by("senior_cell__name", "name"))
        return list(qs.order_by("name"))

    def people(self, rows, cfg):
        current = {getattr(r, f"{f}_id") for r in rows for f, _ in cfg["fields"]} - {None}
        return list(
            Person.objects.filter(church=self.request.user.church)
            .filter(~Q(status=Person.Status.INACTIVE) | Q(pk__in=current))
            .order_by("last_name", "first_name")
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        cfg = self.config()
        rows = self.rows(cfg)
        kind = self.kwargs["kind"]
        ctx.update(
            cfg=cfg,
            kind=kind,
            people=self.people(rows, cfg),
            table=[
                {"obj": r, "slots": [{"field": f, "label": l, "current": getattr(r, f"{f}_id")}
                                     for f, l in cfg["fields"]]}
                for r in rows
            ],
            active=f"assign-{kind}",
        )
        return ctx

    def post(self, request, *args, **kwargs):
        cfg = self.config()
        rows = self.rows(cfg)
        allowed = {p.pk for p in self.people(rows, cfg)}
        changed = 0
        for r in rows:
            touched = []
            for f, _ in cfg["fields"]:
                raw = request.POST.get(f"{f}_{r.pk}")
                if raw is None:
                    continue
                if raw == "":
                    new = None
                elif raw.isdigit() and int(raw) in allowed:
                    new = int(raw)
                else:
                    continue
                if getattr(r, f"{f}_id") != new:
                    setattr(r, f"{f}_id", new)
                    touched.append(f)
            if touched:
                r.save(update_fields=touched)
                changed += 1
        messages.success(request, f"Saved. {changed} row{'s' if changed != 1 else ''} updated." if changed else "No changes to save.")
        return redirect(request.path)
