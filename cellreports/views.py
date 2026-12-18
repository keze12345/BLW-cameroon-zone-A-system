from django.http import Http404
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import FormView, TemplateView

from partnership.models import Arm

from .access import ReportAccess, can_approve
from .forms import ActivityFormSet, NewReportForm, PartnershipFormSet, ReportForm, SoulFormSet
from .models import DEFAULT_ACTIVITIES, CellReport, ReportActivity, ReportPartnership

Status = CellReport.Status


def seed(report):
    """Give a report its standard activity rows and one row per active ministry arm."""
    if not report.activities.exists():
        ReportActivity.objects.bulk_create([
            ReportActivity(report=report, order=i, name=name)
            for i, name in enumerate(DEFAULT_ACTIVITIES)])
    have = set(report.partnerships.values_list("arm_id", flat=True))
    ReportPartnership.objects.bulk_create([
        ReportPartnership(report=report, arm=arm)
        for arm in Arm.objects.filter(is_active=True) if arm.pk not in have])


def back_to(request, default):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect(default)


class ReportAccessMixin(LoginRequiredMixin):
    leaders_only = False

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.access = ReportAccess(request.user)
        if not self.access.allowed or (self.leaders_only and not self.access.led_ids):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class NewReportView(ReportAccessMixin, FormView):
    leaders_only = True
    template_name = "cellreports/new.html"
    form_class = NewReportForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "cells": self.access.led}

    def form_valid(self, form):
        data = form.cleaned_data
        report, _ = CellReport.objects.get_or_create(
            cell=data["cell"], date=data["date"], meeting_type=data["meeting_type"],
            defaults={"church": self.access.church, "created_by": self.request.user})
        if not report.open_for_edit:
            messages.warning(self.request, "That report has already been approved and is locked.")
            return redirect(report)
        seed(report)
        return redirect("cellreports:edit", pk=report.pk)


class EditReportView(ReportAccessMixin, TemplateView):
    leaders_only = True
    template_name = "cellreports/form.html"

    def get_report(self):
        return get_object_or_404(
            CellReport, pk=self.kwargs["pk"], church=self.access.church, cell__in=self.access.led)

    def locked(self, report):
        messages.info(self.request, "This report has been approved by the senior cell leader and can no longer be edited.")
        return redirect(report)

    def build(self, report, data=None):
        return {
            "report": report,
            "form": ReportForm(data, instance=report, cell=report.cell),
            "activities": ActivityFormSet(data, instance=report, prefix="activities"),
            "partnerships": PartnershipFormSet(data, instance=report, prefix="partnerships"),
            "souls": SoulFormSet(data, instance=report, prefix="souls"),
        }

    def get(self, request, *args, **kwargs):
        report = self.get_report()
        if not report.open_for_edit:
            return self.locked(report)
        seed(report)
        return self.render_to_response(self.get_context_data(**self.build(report)))

    def post(self, request, *args, **kwargs):
        report = self.get_report()
        if not report.open_for_edit:
            return self.locked(report)
        parts = self.build(report, request.POST)
        forms = [parts["form"], parts["activities"], parts["partnerships"], parts["souls"]]
        valid = all(f.is_valid() for f in forms)
        if valid and report.status == Status.SUBMITTED and parts["form"].cleaned_data["total_attendance"] <= 0:
            parts["form"].add_error("total_attendance", "A submitted report needs the total attendance.")
            valid = False
        if not valid:
            messages.warning(request, "Please correct the errors below.")
            return self.render_to_response(self.get_context_data(**parts))

        with transaction.atomic():
            for f in forms:
                f.save()
            report.refresh_from_db()
            if request.POST.get("action") == "submit" and report.status == Status.DRAFT:
                if report.total_attendance <= 0:
                    messages.warning(
                        request, "Enter the total attendance before submitting. Your changes are saved as a draft.")
                    return redirect("cellreports:edit", pk=report.pk)
                report.status = Status.SUBMITTED
                report.submitted_at = timezone.now()
                report.save(update_fields=["status", "submitted_at"])
                messages.success(request, "Report submitted to your senior cell leader for approval.")
                return redirect("cellreports:list")
        if report.status == Status.SUBMITTED:
            messages.success(request, "Changes saved.")
            return redirect(report)
        messages.success(request, "Draft saved.")
        return redirect("cellreports:edit", pk=report.pk)


class ApproveView(ReportAccessMixin, View):
    def post(self, request, pk):
        report = get_object_or_404(
            CellReport.objects.select_related("cell__leader", "cell__senior_cell__leader"),
            pk=pk, church=self.access.church)
        if not self.access.can_view(report):
            raise Http404
        if not can_approve(request.user, report):
            raise PermissionDenied
        action = request.POST.get("action")
        label = f"{report.cell.name}, {report.date:%d %b %Y}"
        if action == "approve" and report.status == Status.SUBMITTED:
            report.status = Status.REVIEWED
            report.reviewed_by = request.user
            report.reviewed_at = timezone.now()
            from django.db import transaction as db_transaction
            from finance import services as finance_services
            with db_transaction.atomic():
                report.save(update_fields=["status", "reviewed_by", "reviewed_at"])
                made = finance_services.post_cell_report(report, request.user)
            msg = f"Approved: {label}."
            if made:
                msg += f" {len(made)} entries were sent to Finance for approval."
            messages.success(request, msg)
        elif action == "undo" and report.status == Status.REVIEWED:
            from django.core.exceptions import ValidationError
            from django.db import transaction as db_transaction
            from finance import services as finance_services
            try:
                with db_transaction.atomic():
                    finance_services.withdraw_cell_report(report, request.user)
            except ValidationError as e:
                messages.error(request, " ".join(e.messages))
                return back_to(request, report.get_absolute_url())
            report.status = Status.SUBMITTED
            report.reviewed_by = None
            report.reviewed_at = None
            report.save(update_fields=["status", "reviewed_by", "reviewed_at"])
            messages.success(request, f"Approval withdrawn: {label}. The cell leader can edit it again.")
        else:
            messages.warning(request, "Nothing to change.")
        return back_to(request, report.get_absolute_url())


class RemarkView(ReportAccessMixin, View):
    def post(self, request, pk):
        if not self.access.is_admin:
            raise PermissionDenied
        report = get_object_or_404(CellReport, pk=pk, church=self.access.church)
        if report.status == Status.DRAFT:
            raise PermissionDenied
        report.pastor_remark = request.POST.get("remark", "").strip()[:2000]
        report.save(update_fields=["pastor_remark"])
        messages.success(request, "Remark saved.")
        return redirect(report)
