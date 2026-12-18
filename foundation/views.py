import datetime

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from core.permissions import ChurchStaffRequiredMixin
from people.models import Person

from .access import FoundationMixin
from .forms import BatchForm, EnrolForm, PrincipalForm, TeacherForm
from .logins import create_login
from .models import Batch, ClassAttendance, ClassGroup, Enrolment, FoundationSetup, Teacher
from .register import can_graduate, ensure_sessions, update_exam_score


TABS = ("teachers", "classes", "enrol", "register")


def _ids(values):
    return [int(v) for v in values if str(v).isdigit()]


class BatchListView(FoundationMixin, ListView):
    template_name = "foundation/batch_list.html"
    context_object_name = "batches"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(fs_tab="batches", fs_admin=self.access.is_admin)
        return ctx

    def get_queryset(self):
        return (self.access.batches()
                .annotate(total=Count("enrolments", distinct=True),
                          graduates=Count("enrolments", filter=Q(enrolments__status="graduated"), distinct=True),
                          classes=Count("groups", distinct=True))
                .order_by("-start_date", "-id"))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        setup = FoundationSetup.objects.filter(church=self.access.church).select_related("principal").first()
        ctx.update(fs_tab="batches", fs_admin=self.access.is_admin,
                   is_admin=self.access.is_admin, is_staff=self.access.is_staff,
                   principal=setup.principal if setup else None)
        return ctx


class BatchFormMixin:
    model = Batch
    form_class = BatchForm
    template_name = "foundation/batch_form.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "church": self.request.user.church}


class BatchCreateView(FoundationMixin, BatchFormMixin, CreateView):
    admin_only = True


class BatchUpdateView(FoundationMixin, BatchFormMixin, UpdateView):
    admin_only = True

    def get_queryset(self):
        return self.access.batches()


class SetupView(ChurchStaffRequiredMixin, TemplateView):
    """The admin appoints the principal and creates their login in one step."""
    template_name = "foundation/setup.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        setup = FoundationSetup.objects.filter(church=church).select_related("principal__user").first()
        ctx["setup"] = setup
        if "form" not in ctx:
            ctx["form"] = PrincipalForm(church=church, initial={"principal": setup.principal_id if setup else None})
        return ctx

    def post(self, request, *args, **kwargs):
        church = request.user.church
        form = PrincipalForm(request.POST, church=church)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        person = form.cleaned_data["principal"]
        with transaction.atomic():
            if person and not person.user_id:
                create_login(person, form.cleaned_data["username"], form.cleaned_data["password"])
            FoundationSetup.objects.update_or_create(church=church, defaults={"principal": person})
        messages.success(request, "Principal saved." if person else "Principal removed.")
        return redirect("foundation:list")


class BatchDetailView(FoundationMixin, TemplateView):
    template_name = "foundation/batch_detail.html"
    ADMIN_ACTIONS = ("enrol", "groups", "teacher_add", "place")

    def get_batch(self):
        return get_object_or_404(self.access.batches(), pk=self.kwargs["pk"])

    def current_tab(self, teachers, groups, enrolments):
        a = self.access
        if not a.is_admin:
            return "register"
        asked = self.request.POST.get("tab") or self.request.GET.get("tab", "")
        if asked in TABS:
            return asked
        if not teachers:
            return "teachers"
        if not groups:
            return "classes"
        if not enrolments:
            return "enrol"
        return "register"

    def back(self, batch, tab):
        url = f"{batch.get_absolute_url()}?tab={tab}"
        cf = self.request.POST.get("class_filter", "")
        if tab == "register" and cf:
            url += f"&class={cf}"
        return redirect(url)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        batch, a = self.get_batch(), self.access
        sessions = ensure_sessions(batch)
        marks = {(eid, sid): score for eid, sid, score in
                 ClassAttendance.objects.filter(session__in=sessions)
                 .values_list("enrolment_id", "session_id", "score")}
        enrolments = list(a.students(batch).select_related("person", "group", "person__cell_membership__cell"))
        group_qs = batch.groups.all() if a.is_admin else batch.groups.filter(teachers__in=a.me)
        groups_raw = list(group_qs.prefetch_related("teachers"))
        teachers = list(Teacher.objects.filter(church=batch.church).select_related("person__user"))
        tab = self.current_tab(teachers, groups_raw, enrolments)

        unplaced = [e for e in enrolments if e.group_id is None] if a.is_admin else []
        cf = self.request.POST.get("class_filter") or self.request.GET.get("class", "")
        valid = {g.pk for g in groups_raw}
        if cf == "none" and a.is_admin:
            shown = unplaced
        elif cf.isdigit() and int(cf) in valid:
            shown = [e for e in enrolments if e.group_id == int(cf)]
        else:
            cf, shown = "", enrolments

        rows = [{"e": e, "eligible": can_graduate(e, batch),
                 "cells": [(s, (e.pk, s.pk) in marks, marks.get((e.pk, s.pk))) for s in sessions]}
                for e in shown]
        held = [s for s in sessions if any((e.pk, s.pk) in marks for e in shown)]
        missed = []
        if held:
            missed = [e for e in shown
                      if e.status == Enrolment.Status.ONGOING and (e.pk, held[-1].pk) not in marks]

        by_group = {}
        for e in enrolments:
            by_group.setdefault(e.group_id, []).append(e)
        groups = [{"g": g, "n": len(by_group.get(g.pk, [])), "students": by_group.get(g.pk, []),
                   "tids": {t.pk for t in g.teachers.all()}} for g in groups_raw]
        by_teacher = {}
        for g in groups_raw:
            for t in g.teachers.all():
                by_teacher.setdefault(t.pk, []).append(g.name)
        chips = [{"key": "", "label": "All", "n": len(enrolments)}]
        chips += [{"key": str(i["g"].pk), "label": i["g"].name, "n": i["n"]} for i in groups]
        if unplaced:
            chips.append({"key": "none", "label": "Not in a class", "n": len(unplaced)})

        setup = FoundationSetup.objects.filter(church=batch.church).select_related("principal").first()
        ctx.update(
            fs_tab="register", fs_admin=a.is_admin,
            batch=batch, sessions=sessions, rows=rows, missed=missed, statuses=Enrolment.Status.choices,
            last_held=held[-1] if held else None, is_admin=a.is_admin, is_staff=a.is_staff,
            principal=setup.principal if setup else None,
            tab=tab, class_filter=cf, chips=chips,
            groups=groups, group_objs=groups_raw, unplaced=unplaced,
            teachers=teachers,
            teacher_rows=[{"t": t, "classes": by_teacher.get(t.person_id, [])} for t in teachers],
            stat={"students": len(enrolments), "classes": len(groups), "teachers": len(teachers),
                  "graduated": sum(1 for e in enrolments if e.status == Enrolment.Status.GRADUATED)},
        )
        if a.is_admin:
            ctx.setdefault("enrol_form", EnrolForm(batch=batch))
            ctx["enrol_count"] = ctx["enrol_form"].fields["people"].queryset.count()
            ctx.setdefault("teacher_form", TeacherForm())
        return ctx

    def post(self, request, *args, **kwargs):
        batch, action = self.get_batch(), request.POST.get("action")
        if action in self.ADMIN_ACTIONS and not self.access.is_admin:
            messages.error(request, "Only the principal or church staff can do that.")
            return self.back(batch, "register")
        if action == "enrol":
            form = EnrolForm(request.POST, batch=batch)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(enrol_form=form, **kwargs))
            group, people = form.cleaned_data["group"], form.cleaned_data["people"]
            for person in people:
                Enrolment.objects.create(batch=batch, person=person, group=group)
            messages.success(request, f"{len(people)} enrolled into {group.name}.")
            return self.back(batch, "enrol")
        if action == "teacher_add":
            form = TeacherForm(request.POST)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(teacher_form=form, **kwargs))
            d = form.cleaned_data
            with transaction.atomic():
                person = Person.objects.create(
                    church=batch.church, first_name=d["first_name"].strip(), last_name=d["last_name"].strip(),
                    phone=d["phone"].strip(), status=Person.Status.WORKER)
                create_login(person, d["username"], d["password"])
                Teacher.objects.create(church=batch.church, person=person)
            messages.success(request, f"Teacher added. Login username: {d['username']}")
            return self.back(batch, "teachers")
        if action == "groups":
            self.save_groups(batch)
            return self.back(batch, "classes")
        if action == "place":
            self.save_placements(batch)
            return self.back(batch, "classes")
        self.save_register(batch)
        return self.back(batch, "register")

    def save_placements(self, batch):
        groups = {g.pk: g for g in batch.groups.all()}
        placed = 0
        for e in batch.enrolments.filter(group__isnull=True):
            gid = self.request.POST.get(f"group_{e.pk}", "")
            if gid.isdigit() and int(gid) in groups:
                e.group = groups[int(gid)]
                e.save(update_fields=["group"])
                placed += 1
        messages.success(self.request, f"{placed} student{'s' if placed != 1 else ''} placed in a class.")

    def _teachers(self, batch, raw):
        return Person.objects.filter(church=batch.church, foundation_teacher__isnull=False, pk__in=_ids(raw))

    def save_groups(self, batch):
        post = self.request.POST
        with transaction.atomic():
            for g in batch.groups.all():
                if f"classrow_{g.pk}" in post:
                    g.teachers.set(self._teachers(batch, post.getlist(f"teachers_{g.pk}")))
            name = " ".join(post.get("new_name", "").split())[:80]
            if name:
                if batch.groups.filter(name__iexact=name).exists():
                    messages.error(self.request, f"A class called {name} already exists.")
                else:
                    g = ClassGroup.objects.create(batch=batch, name=name)
                    g.teachers.set(self._teachers(batch, post.getlist("new_teachers")))
        messages.success(self.request, "Classes saved.")

    def save_register(self, batch):
        post, a = self.request.POST, self.access
        sessions, refused = ensure_sessions(batch), []
        groups = {g.pk: g for g in batch.groups.all()}
        with transaction.atomic():
            if a.is_admin:
                for s in sessions:
                    if f"title_{s.pk}" in post:
                        s.title = post[f"title_{s.pk}"].strip()[:120]
                    raw = post.get(f"date_{s.pk}", "").strip()
                    if f"date_{s.pk}" in post:
                        try:
                            s.date = datetime.date.fromisoformat(raw) if raw else None
                        except ValueError:
                            pass
                    s.save()
            for e in a.students(batch).select_related("person"):
                if f"row_{e.pk}" not in post:
                    continue
                wanted = {}
                for s in sessions:
                    raw = post.get(f"score_{e.pk}_{s.pk}", "").strip()
                    score = min(100, int(raw)) if raw.isdigit() else None
                    if f"present_{e.pk}_{s.pk}" in post or score is not None:  # a mark counts as present
                        wanted[s.pk] = score
                ClassAttendance.objects.filter(enrolment=e, session__in=sessions).exclude(
                    session_id__in=wanted).delete()
                for sid, score in wanted.items():
                    ClassAttendance.objects.update_or_create(
                        session_id=sid, enrolment=e, defaults={"score": score})
                e.classes_attended = len(wanted)
                update_exam_score(e)
                status = e.status
                if a.is_admin:
                    if f"group_{e.pk}" in post:
                        gid = post[f"group_{e.pk}"]
                        e.group = groups.get(int(gid)) if gid.isdigit() else None
                    status = post.get(f"status_{e.pk}")
                    if status not in Enrolment.Status.values:
                        status = e.status
                    if status == Enrolment.Status.GRADUATED and not can_graduate(e, batch):
                        status = Enrolment.Status.ONGOING
                        refused.append(e.person.full_name)
                    e.graduated_on = (e.graduated_on or timezone.localdate()) \
                        if status == Enrolment.Status.GRADUATED else None
                e.status = status
                e.save()
        if refused:
            messages.warning(self.request, "Not graduated (lessons or marks incomplete): " + ", ".join(refused))
        messages.success(self.request, "Register saved.")


class CertificateView(FoundationMixin, TemplateView):
    template_name = "foundation/certificate.html"
    admin_only = True

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        e = get_object_or_404(
            Enrolment.objects.select_related("person", "batch__teacher"),
            pk=self.kwargs["pk"], batch__church=self.request.user.church, status=Enrolment.Status.GRADUATED)
        ctx.update(enrolment=e, church=self.request.user.church)
        return ctx
