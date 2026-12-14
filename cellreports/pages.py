import csv

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.generic import TemplateView

from people.models import Person
from structure.models import CellMembership

from . import analysis
from .access import can_approve
from .models import CellReport
from .views import ReportAccessMixin

Status = CellReport.Status


class ReportListView(ReportAccessMixin, TemplateView):
    template_name = "cellreports/list.html"

    def scope_label(self):
        access = self.access
        if access.role == "admin":
            return "Whole church"
        if access.role == "senior":
            return "All cells under " + ", ".join(s.name for s in access.senior_cells)
        return "Your cell: " + ", ".join(c.name for c in access.led)

    def get(self, request, *args, **kwargs):
        access = self.access
        data = analysis.analyse(request.GET, access, timezone.localdate())
        if request.GET.get("export") == "csv":
            return self.export(data)
        for report in data["table"]:
            report.can_edit = access.can_edit(report)
        for report in data["pending"]:
            report.can_approve = can_approve(request.user, report)
        data.update(
            is_admin=access.is_admin,
            role=access.role,
            scope_label=self.scope_label(),
            can_create=bool(access.led_ids),
            my_open=CellReport.objects.filter(
                church=access.church, cell__in=access.led, status__in=[Status.DRAFT, Status.SUBMITTED]
            ).select_related("cell").order_by("-date"),
        )
        return self.render_to_response(self.get_context_data(**data))

    def export(self, data):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="cell-reports-{data["start"]}-to-{data["end"]}.csv"')
        writer = csv.writer(response)
        writer.writerow([
            "Date", "Senior cell", "Cell", "Meeting", "Status", "Attendance", "First-timers", "Saved",
            "Filled with Holy Ghost", "Offerings", "Tithes", "Thanksgiving", "Seed", "First fruit",
            "Total finance", "Number of partners", "Total partnership", "Submitted at"])
        for r in data["table_qs"]:
            writer.writerow([
                r.date, r.cell.senior_cell.name if r.cell.senior_cell else "", r.cell.name,
                r.meeting_type, r.get_status_display(), r.total_attendance, r.first_timers, r.saved,
                r.filled_with_holy_ghost, r.offerings, r.tithes, r.thanksgiving, r.seed, r.first_fruit,
                r.total_offering, r.number_of_partners, r.partner_total or 0,
                r.submitted_at.strftime("%Y-%m-%d %H:%M") if r.submitted_at else ""])
        return response


class ReportDetailView(ReportAccessMixin, TemplateView):
    template_name = "cellreports/detail.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        report = get_object_or_404(
            CellReport.objects.select_related(
                "cell__senior_cell__leader", "cell__leader", "reviewed_by"),
            pk=self.kwargs["pk"], church=self.access.church)
        if not self.access.can_view(report):
            raise Http404

        present = report.attendees.order_by("first_name", "last_name")
        members = CellMembership.objects.filter(cell=report.cell).values("person_id")
        absent = (Person.objects.filter(pk__in=members)
                  .exclude(pk__in=present.values("pk")).order_by("first_name", "last_name"))
        partnerships = list(report.partnerships.select_related("arm"))
        ctx.update(
            report=report,
            can_edit=self.access.can_edit(report),
            can_approve=(report.status in (Status.SUBMITTED, Status.REVIEWED)
                         and can_approve(self.request.user, report)),
            can_remark=self.access.is_admin and report.status != Status.DRAFT,
            present=present,
            absent=absent,
            activities=report.activities.all(),
            finance=[("Offerings", report.offerings), ("Tithes", report.tithes),
                     ("Thanksgiving", report.thanksgiving), ("Seed", report.seed),
                     ("First fruit", report.first_fruit)],
            partnerships=partnerships,
            partnership_total=sum(p.amount for p in partnerships),
            souls=report.souls.all(),
        )
        return ctx
