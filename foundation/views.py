import datetime

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from core.permissions import ChurchScopedMixin, ChurchStaffRequiredMixin

from .forms import BatchForm, EnrolForm
from .models import Batch, ClassAttendance, Enrolment
from .register import ensure_sessions


class BatchListView(ChurchScopedMixin, ListView):
    model = Batch
    template_name = "foundation/batch_list.html"
    context_object_name = "batches"

    def get_queryset(self):
        return (
            super().get_queryset()
            .select_related("teacher")
            .annotate(
                total=Count("enrolments"),
                graduates=Count("enrolments", filter=Q(enrolments__status="graduated")),
            )
            .order_by("-start_date", "-id")
        )


class BatchFormMixin:
    model = Batch
    form_class = BatchForm
    template_name = "foundation/batch_form.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "church": self.request.user.church}


class BatchCreateView(ChurchStaffRequiredMixin, BatchFormMixin, CreateView):
    pass


class BatchUpdateView(ChurchScopedMixin, BatchFormMixin, UpdateView):
    pass


class BatchDetailView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "foundation/batch_detail.html"

    def get_batch(self):
        return get_object_or_404(Batch, pk=self.kwargs["pk"], church=self.request.user.church)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        batch = self.get_batch()
        sessions = ensure_sessions(batch)
        marks = set(ClassAttendance.objects.filter(session__in=sessions)
                    .values_list("enrolment_id", "session_id"))
        enrolments = list(batch.enrolments.select_related("person"))
        rows = [{"e": e, "eligible": e.classes_attended >= batch.total_classes,
                 "cells": [(s, (e.pk, s.pk) in marks) for s in sessions]} for e in enrolments]
        held = [s for s in sessions if any((e.pk, s.pk) in marks for e in enrolments)]
        missed = []
        if held:
            last = held[-1]
            missed = [e for e in enrolments
                      if e.status == Enrolment.Status.ONGOING and (e.pk, last.pk) not in marks]
        ctx.update(batch=batch, sessions=sessions, rows=rows, missed=missed,
                   last_held=held[-1] if held else None, statuses=Enrolment.Status.choices)
        ctx.setdefault("enrol_form", EnrolForm(batch=batch))
        return ctx

    def post(self, request, *args, **kwargs):
        batch = self.get_batch()
        if request.POST.get("action") == "enrol":
            form = EnrolForm(request.POST, batch=batch)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(enrol_form=form))
            for person in form.cleaned_data["people"]:
                Enrolment.objects.create(batch=batch, person=person)
            messages.success(request, "People enrolled.")
        else:
            self.save_register(batch)
        return redirect(batch)

    def save_register(self, batch):
        post = self.request.POST
        sessions = ensure_sessions(batch)
        refused = []
        with transaction.atomic():
            for s in sessions:
                if f"title_{s.pk}" in post:
                    s.title = post[f"title_{s.pk}"].strip()[:120]
                if f"date_{s.pk}" in post:
                    raw = post[f"date_{s.pk}"].strip()
                    try:
                        s.date = datetime.date.fromisoformat(raw) if raw else None
                    except ValueError:
                        pass
                s.save()
            for e in batch.enrolments.select_related("person"):
                if f"row_{e.pk}" not in post:  # enrolled after this page was opened
                    continue
                wanted = {s.pk for s in sessions if f"present_{e.pk}_{s.pk}" in post}
                ClassAttendance.objects.filter(enrolment=e, session__in=sessions) \
                    .exclude(session_id__in=wanted).delete()
                ClassAttendance.objects.bulk_create(
                    [ClassAttendance(session_id=sid, enrolment=e) for sid in wanted],
                    ignore_conflicts=True)
                e.classes_attended = len(wanted)
                status = post.get(f"status_{e.pk}")
                if status not in Enrolment.Status.values:
                    status = e.status
                if status == Enrolment.Status.GRADUATED and e.classes_attended < batch.total_classes:
                    status = Enrolment.Status.ONGOING
                    refused.append(e.person.full_name)
                e.status = status
                e.graduated_on = (e.graduated_on or timezone.localdate()) \
                    if status == Enrolment.Status.GRADUATED else None
                e.save()
        if refused:
            messages.warning(self.request, "Not graduated (classes incomplete): " + ", ".join(refused))
        messages.success(self.request, "Register saved.")


class CertificateView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "foundation/certificate.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        e = get_object_or_404(
            Enrolment.objects.select_related("person", "batch__teacher"),
            pk=self.kwargs["pk"], batch__church=self.request.user.church,
            status=Enrolment.Status.GRADUATED)
        ctx.update(enrolment=e, church=self.request.user.church)
        return ctx
