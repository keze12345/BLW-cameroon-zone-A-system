from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.generic import TemplateView

from people.models import intl_digits
from structure.models import CellMembership

from .access import FollowAccess
from .engine import refresh
from .forms import LogForm
from .models import FollowUp, FollowUpLog


def wa_link(fu, church):
    p = fu.person
    number = p.whatsapp or p.phone
    if not number:
        return ""
    try:
        digits = intl_digits(number)
    except Exception:
        return ""
    if not digits:
        return ""
    if fu.reason == FollowUp.Reason.ABSENT:
        text = (f"Hello {p.first_name}, we have missed you at {church.name}. "
                f"Is everything okay? We would love to see you again.")
    else:
        text = (f"Hello {p.first_name}, thank you for visiting {church.name}. "
                f"We would love to have you back with us this Sunday!")
    return f"https://wa.me/{digits}?text={quote(text)}"


class FollowMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.access = FollowAccess(request.user)
        if not self.access.allowed:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class FollowUpListView(FollowMixin, TemplateView):
    template_name = "followup/list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.access.church
        refresh(church)  # keep the list current whenever someone opens it

        base = self.access.scope(FollowUp.objects.select_related("person", "assigned_to"))
        get = self.request.GET
        status = get.get("status", "open")
        reason = get.get("reason", "")
        q = get.get("q", "").strip()

        qs = base
        if status == "open":
            qs = qs.filter(status__in=FollowUp.OPEN_STATUSES)
        elif status in dict(FollowUp.Status.choices):
            qs = qs.filter(status=status)
        if reason in dict(FollowUp.Reason.choices):
            qs = qs.filter(reason=reason)
        if q:
            qs = qs.filter(
                Q(person__first_name__icontains=q) | Q(person__last_name__icontains=q)
                | Q(person__phone__icontains=q)
            )

        rows = list(qs.order_by("-missed", "-opened_on")[:300])
        cells = dict(
            CellMembership.objects.filter(person_id__in=[r.person_id for r in rows])
            .values_list("person_id", "cell__name")
        )
        for r in rows:
            r.cell_name = cells.get(r.person_id, "")
            r.wa = wa_link(r, church)

        today = timezone.localdate()
        open_qs = base.filter(status__in=FollowUp.OPEN_STATUSES)
        ctx.update(
            rows=rows,
            status=status, reason=reason, q=q,
            status_choices=[("open", "Open")] + list(FollowUp.Status.choices),
            reason_choices=FollowUp.Reason.choices,
            kpi={
                "open": open_qs.count(),
                "todo": open_qs.filter(status=FollowUp.Status.TODO).count(),
                "first_timers": open_qs.filter(reason=FollowUp.Reason.FIRST_TIMER).count(),
                "absent": open_qs.filter(reason=FollowUp.Reason.ABSENT).count(),
                "returned": base.filter(
                    status=FollowUp.Status.RETURNED,
                    closed_on__year=today.year, closed_on__month=today.month,
                ).count(),
            },
            absent_after=__import__("followup.engine", fromlist=["threshold"]).threshold(),
        )
        return ctx


class FollowUpDetailView(FollowMixin, TemplateView):
    template_name = "followup/detail.html"

    def get_obj(self):
        qs = self.access.scope(FollowUp.objects.select_related("person", "assigned_to"))
        return get_object_or_404(qs, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        fu = self.get_obj()
        cell = CellMembership.objects.filter(person=fu.person).select_related("cell").first()
        ctx.update(
            fu=fu,
            logs=fu.logs.select_related("by"),
            wa=wa_link(fu, self.access.church),
            cell=cell.cell if cell else None,
        )
        if "form" not in ctx:
            ctx["form"] = LogForm(initial={"status": fu.status})
        return ctx

    def post(self, request, *args, **kwargs):
        fu = self.get_obj()
        form = LogForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form, **kwargs))
        d = form.cleaned_data
        if d["note"] or d["action"] != FollowUpLog.Action.NOTE:
            FollowUpLog.objects.create(followup=fu, action=d["action"], note=d["note"], by=request.user)
        if d["status"] != fu.status:
            fu.status = d["status"]
            fu.closed_on = None if fu.is_open else timezone.localdate()
            fu.save(update_fields=["status", "closed_on"])
        messages.success(request, "Follow-up updated.")
        return redirect("followup:detail", pk=fu.pk)
