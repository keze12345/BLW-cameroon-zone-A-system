"""One page per task: teachers, classes, lessons, assigning students, assigning teachers."""
import datetime
from functools import cached_property

from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import TemplateView

from accounts.models import User
from people.models import Person

from core.permissions import is_church_staff

from .access import FoundationMixin
from .logins import create_login
from .models import (Batch, ClassAttendance, ClassGroup, Enrolment, Teacher)
from .register import ensure_sessions

# From the curriculum you pasted. Only ever fills blank titles, and every title stays editable.
STANDARD_TITLES = [
    "The New Creature", "The Holy Spirit", "Christian Doctrines", "Evangelism", "Cell Ministry",
    "Christian Character and Prosperity", "The Local Assembly and Loveworld Inc.",
]
MAX_LESSONS = 30


def _pk(value):
    value = str(value or "")
    return int(value) if value.isdigit() else 0


def _name(value, size=80):
    return " ".join((value or "").split())[:size]


def sync_teachers(church):
    """Anyone already teaching a class (from before this tab existed) joins the pool."""
    ids = set(ClassGroup.objects.filter(batch__church=church).values_list("teachers", flat=True))
    ids |= set(Batch.objects.filter(church=church, teacher__isnull=False).values_list("teacher_id", flat=True))
    ids.discard(None)
    have = set(Teacher.objects.filter(church=church).values_list("person_id", flat=True))
    Teacher.objects.bulk_create(
        [Teacher(church=church, person_id=i, approved=True) for i in ids - have], ignore_conflicts=True)


def pool_people(church):
    people = [t.person for t in Teacher.objects.filter(church=church, approved=True).select_related("person")]
    return sorted(people, key=lambda p: p.full_name.lower())


def _date(raw):
    try:
        return datetime.date.fromisoformat((raw or "").strip())
    except ValueError:
        return None


def cert_state(t):
    from django.utils import timezone
    if not t.certified_on:
        return "none"
    if t.certificate_expires and t.certificate_expires < timezone.localdate():
        return "expired"
    return "valid"


class TabMixin(FoundationMixin):
    admin_only = True
    fs_tab = ""
    url_name = ""

    @cached_property
    def batch(self):
        batches = self.access.batches().order_by("-start_date", "-id")
        pk = _pk(self.request.POST.get("batch") or self.request.GET.get("batch"))
        return (batches.filter(pk=pk).first() if pk else None) or batches.first()

    def back(self, batch=None):
        url = reverse(self.url_name)
        return redirect(f"{url}?batch={batch.pk}" if batch else url)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(batch=self.batch, fs_tab=self.fs_tab, fs_admin=True,
                   picker=list(self.access.batches().order_by("-start_date", "-id")),
                   picker_url=reverse(self.url_name))
        return ctx


# ------------------------------------------------------------------ teachers
class TeachersView(TabMixin, TemplateView):
    template_name = "foundation/teachers.html"
    fs_tab, url_name = "teachers", "foundation:teachers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        sync_teachers(church)
        pool = list(Teacher.objects.filter(church=church).select_related("person__user"))
        rows = []
        for t in pool:
            p = t.person
            classes = ClassGroup.objects.filter(teachers=p, batch__church=church).select_related("batch")
            rows.append({
                "tid": t.pk, "person": p, "t": t, "cert": cert_state(t),
                "classes": [f"{g.name} ({g.batch.name})" for g in classes],
                "students": Enrolment.objects.filter(teacher=p, status=Enrolment.Status.ONGOING).count()})
        taken = {t.person_id for t in pool}
        ctx.update(rows=rows, candidates=Person.objects.filter(church=church)
                   .exclude(status=Person.Status.INACTIVE).exclude(pk__in=taken)
                   .order_by("first_name", "last_name"))
        return ctx

    def post(self, request, *args, **kwargs):
        church, post, action = request.user.church, request.POST, request.POST.get("action")
        if action == "add":
            person = Person.objects.filter(church=church, pk=_pk(post.get("person"))).first()
            if not person:
                messages.error(request, "Choose a member.")
            else:
                Teacher.objects.get_or_create(church=church, person=person,
                                              defaults={"approved": is_church_staff(request.user)})
                messages.success(request, f"{person.full_name} is now a teacher.")
        elif action == "remove":
            t = get_object_or_404(Teacher, pk=_pk(post.get("teacher")), church=church)
            p = t.person
            with transaction.atomic():
                for g in ClassGroup.objects.filter(batch__church=church, teachers=p):
                    g.teachers.remove(p)
                Enrolment.objects.filter(batch__church=church, teacher=p).update(teacher=None)
                Batch.objects.filter(church=church, teacher=p).update(teacher=None)
                t.delete()
            messages.success(request, f"{p.full_name} was removed from the teachers. Their students are unassigned.")
        elif action == "certify":
            t = get_object_or_404(Teacher, pk=_pk(post.get("teacher")), church=church)
            t.trained_on, t.certified_on = _date(post.get("trained_on")), _date(post.get("certified_on"))
            t.certificate_expires = _date(post.get("certificate_expires"))
            t.save(update_fields=["trained_on", "certified_on", "certificate_expires"])
            messages.success(request, f"Training details saved for {t.person.full_name}.")
        elif action == "login":
            self.make_login(request, church)
        elif action in ("approve", "revoke"):
            if not is_church_staff(request.user):
                messages.error(request, "Only the pastor or secretary can approve teachers.")
            else:
                t = get_object_or_404(Teacher, pk=_pk(post.get("teacher")), church=church)
                t.approved = action == "approve"
                t.save(update_fields=["approved"])
                messages.success(request, f"{t.person.full_name} is {'approved' if t.approved else 'no longer approved'}.")
        return self.back(self.batch)

    def make_login(self, request, church):
        post = request.POST
        t = get_object_or_404(Teacher, pk=_pk(post.get("teacher")), church=church)
        person = t.person
        username, password = post.get("username", "").strip(), post.get("password", "")
        if person.user_id:
            messages.error(request, f"{person.full_name} already has a login.")
            return
        if not username:
            messages.error(request, "Choose a username.")
            return
        if User.objects.filter(username__iexact=username).exists():
            messages.error(request, "That username is already taken.")
            return
        try:
            validate_password(password)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
            return
        user = create_login(person, username, password)
        if user.church_id != church.pk:
            user.church = church
            user.save(update_fields=["church"])
        messages.success(request, f"Login {user.username} created for {person.full_name}.")


# ------------------------------------------------------------------ classes
class ClassesView(TabMixin, TemplateView):
    template_name = "foundation/classes.html"
    fs_tab, url_name = "classes", "foundation:classes"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        if self.batch:
            ctx["groups"] = list(self.batch.groups.prefetch_related("teachers")
                                 .annotate(n=Count("enrolments")))
        return ctx

    def post(self, request, *args, **kwargs):
        batch, post, action = self.batch, request.POST, request.POST.get("action")
        if not batch:
            return self.back()
        if action == "add":
            name = _name(post.get("name"))
            if not name:
                messages.error(request, "Give the class a name.")
            elif batch.groups.filter(name__iexact=name).exists():
                messages.error(request, f"A class called {name} already exists.")
            else:
                ClassGroup.objects.create(batch=batch, name=name)
                messages.success(request, f"{name} added.")
        elif action in ("rename", "delete"):
            g = batch.groups.filter(pk=_pk(post.get("group"))).first()
            if not g:
                messages.error(request, "That class was not found.")
            elif action == "rename":
                name = _name(post.get("name"))
                if not name:
                    messages.error(request, "Give the class a name.")
                elif batch.groups.filter(name__iexact=name).exclude(pk=g.pk).exists():
                    messages.error(request, f"A class called {name} already exists.")
                else:
                    g.name = name
                    g.save(update_fields=["name"])
                    messages.success(request, "Class renamed.")
            else:
                with transaction.atomic():
                    batch.enrolments.filter(group=g).update(group=None, teacher=None)
                    label = g.name
                    g.delete()
                messages.success(request, f"{label} deleted. Its students are now unassigned.")
        return self.back(batch)


# ------------------------------------------------------------------ lessons
class LessonsView(TabMixin, TemplateView):
    template_name = "foundation/lessons.html"
    fs_tab, url_name = "lessons", "foundation:lessons"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        batch = self.batch
        if batch:
            sessions = ensure_sessions(batch)
            held = dict(ClassAttendance.objects.filter(session__in=sessions)
                        .values_list("session_id").annotate(n=Count("id")))
            ctx["lessons"] = [(s, held.get(s.pk, 0)) for s in sessions]
        return ctx

    def save_fields(self, sessions):
        post = self.request.POST
        for s in sessions:
            if f"title_{s.pk}" in post:
                s.title = _name(post[f"title_{s.pk}"], 120)
            if f"date_{s.pk}" in post:
                raw = post[f"date_{s.pk}"].strip()
                try:
                    s.date = datetime.date.fromisoformat(raw) if raw else None
                except ValueError:
                    pass
            s.save()

    def post(self, request, *args, **kwargs):
        batch, action = self.batch, request.POST.get("action")
        if not batch:
            return self.back()
        sessions = ensure_sessions(batch)
        self.save_fields(sessions)
        if action == "add":
            if batch.total_classes >= MAX_LESSONS:
                messages.error(request, f"A batch can have at most {MAX_LESSONS} lessons.")
            else:
                batch.total_classes += 1
                batch.save(update_fields=["total_classes"])
                ensure_sessions(batch)
                messages.success(request, f"Lesson {batch.total_classes} added.")
        elif action == "remove":
            last = batch.sessions.filter(number=batch.total_classes).first()
            if batch.total_classes <= 1:
                messages.error(request, "A batch needs at least one lesson.")
            elif last and last.marks.exists():
                messages.error(request, f"Lesson {last.number} already has attendance recorded, so it cannot be removed.")
            else:
                if last:
                    last.delete()
                batch.total_classes -= 1
                batch.save(update_fields=["total_classes"])
                messages.success(request, "Last lesson removed.")
        elif action == "fill":
            for s in batch.sessions.filter(title=""):
                if s.number <= len(STANDARD_TITLES):
                    s.title = STANDARD_TITLES[s.number - 1]
                    s.save(update_fields=["title"])
            messages.success(request, "Blank titles filled. You can edit any of them.")
        else:
            messages.success(request, "Lessons saved.")
        return self.back(batch)


# ------------------------------------------------------------------ assign teachers to classes
class AssignTeachersView(TabMixin, TemplateView):
    template_name = "foundation/assign_teachers.html"
    fs_tab, url_name = "assign_teachers", "foundation:assign_teachers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        sync_teachers(church)
        ctx["teachers"] = pool_people(church)
        if self.batch:
            ctx["rows"] = [{"g": g, "n": g.n, "tids": {t.pk for t in g.teachers.all()}}
                           for g in self.batch.groups.prefetch_related("teachers")
                           .annotate(n=Count("enrolments"))]
        return ctx

    def post(self, request, *args, **kwargs):
        batch, church, post = self.batch, request.user.church, request.POST
        if not batch:
            return self.back()
        sync_teachers(church)
        pool = set(Teacher.objects.filter(church=church, approved=True).values_list("person_id", flat=True))
        with transaction.atomic():
            for g in batch.groups.all():
                if f"present_{g.pk}" not in post:
                    continue
                wanted = {_pk(i) for i in post.getlist(f"t_{g.pk}")} & pool
                g.teachers.set(Person.objects.filter(church=church, pk__in=wanted))
                batch.enrolments.filter(group=g, teacher__isnull=False).exclude(
                    teacher__in=g.teachers.all()).update(teacher=None)
        messages.success(request, "Class teachers saved.")
        return self.back(batch)


# ------------------------------------------------------------------ assign students to classes
class AssignStudentsView(TabMixin, TemplateView):
    template_name = "foundation/assign_students.html"
    fs_tab, url_name = "assign_students", "foundation:assign_students"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        batch = self.batch
        if not batch:
            return ctx
        groups = list(batch.groups.prefetch_related("teachers"))
        everyone = batch.enrolments.select_related("person", "group", "teacher")
        show = self.request.GET.get("show", "")
        rows = everyone.filter(group__isnull=True) if show == "unassigned" else everyone
        options = {}
        for g in groups:
            for t in g.teachers.all():
                options.setdefault(t.pk, (t, []))[1].append(g.pk)
        ctx.update(
            groups=groups, rows=list(rows), show=show,
            total=everyone.count(), unassigned=everyone.filter(group__isnull=True).count(),
            teacher_opts=sorted(((t, "," + ",".join(map(str, ids)) + ",") for t, ids in options.values()),
                                key=lambda x: x[0].full_name.lower()))
        return ctx

    def place(self, e, group, tid, warn):
        teachers = list(group.teachers.all()) if group else []
        teacher = next((t for t in teachers if str(t.pk) == str(tid)), None)
        if tid and teacher is None:
            warn.append(e.person.full_name)
        elif not tid and len(teachers) == 1:
            teacher = teachers[0]
        e.group, e.teacher = group, teacher
        e.save(update_fields=["group", "teacher"])

    def post(self, request, *args, **kwargs):
        batch, post, action = self.batch, request.POST, request.POST.get("action")
        if not batch:
            return self.back()
        groups = {g.pk: g for g in batch.groups.prefetch_related("teachers")}
        warn = []
        with transaction.atomic():
            if action == "bulk":
                group = groups.get(_pk(post.get("bulk_group")))
                picked = {_pk(i) for i in post.getlist("sel")}
                if not group or not picked:
                    messages.error(request, "Tick the students and choose a class.")
                    return self.back(batch)
                tids = {t.pk for t in group.teachers.all()}
                for e in batch.enrolments.filter(pk__in=picked).select_related("person"):
                    self.place(e, group, e.teacher_id if e.teacher_id in tids else "", warn)
                messages.success(request, f"{len(picked)} students moved to {group.name}.")
            else:
                for e in batch.enrolments.select_related("person"):
                    if f"group_{e.pk}" not in post:
                        continue
                    self.place(e, groups.get(_pk(post.get(f"group_{e.pk}"))),
                               post.get(f"teacher_{e.pk}", ""), warn)
                messages.success(request, "Placements saved.")
        if warn:
            messages.warning(request, "Teacher is not in that class, left unassigned: " + ", ".join(warn))
        return self.back(batch)


# ------------------------------------------------------------------ graduates and post-graduation assessment
class GraduatesView(TabMixin, TemplateView):
    template_name = "foundation/graduates.html"
    fs_tab, url_name = "graduates", "foundation:graduates"

    def progress_rows(self, grads):
        from attendance.models import Attendance, Service
        from baptism.models import Baptism
        from structure.models import DepartmentMembership
        ids = [e.person_id for e in grads]
        baptised = set(Baptism.objects.filter(person_id__in=ids, status=Baptism.Status.BAPTISED)
                       .values_list("person_id", flat=True))
        depts = {}
        for pid, name in DepartmentMembership.objects.filter(person_id__in=ids).values_list(
                "person_id", "department__name"):
            depts.setdefault(pid, []).append(name)
        church = self.request.user.church
        rows = []
        for e in grads:
            since = e.graduated_on
            held = attended = None
            if since:
                services = Service.objects.filter(church=church, date__gte=since)
                held = services.count()
                attended = Attendance.objects.filter(person_id=e.person_id, service__in=services).count()
            cell = getattr(e.person, "cell_membership", None)
            rows.append({"e": e, "cell": cell.cell.name if cell else "", "depts": depts.get(e.person_id, []),
                         "baptised": e.person_id in baptised, "attended": attended, "held": held,
                         "assessed": bool(e.assessed_on or e.assessment_note)})
        return rows

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        if self.batch:
            grads = list(self.batch.enrolments.filter(status=Enrolment.Status.GRADUATED)
                         .select_related("person__cell_membership__cell"))
            rows = self.progress_rows(grads)
            show = self.request.GET.get("show", "")
            ctx.update(
                show=show,
                rows=[r for r in rows if not r["assessed"]] if show == "pending" else rows,
                stat={"total": len(rows), "assessed": sum(r["assessed"] for r in rows),
                      "pending": sum(not r["assessed"] for r in rows),
                      "in_cell": sum(bool(r["cell"]) for r in rows),
                      "in_dept": sum(bool(r["depts"]) for r in rows),
                      "baptised": sum(r["baptised"] for r in rows)})
        return ctx

    def post(self, request, *args, **kwargs):
        import datetime
        batch, post = self.batch, request.POST
        if not batch:
            return self.back()
        today = datetime.date.today()
        for e in batch.enrolments.filter(status=Enrolment.Status.GRADUATED):
            if f"note_{e.pk}" in post:
                e.assessment_note = _name(post[f"note_{e.pk}"], 255)
                e.assessed_on = _date(post.get(f"date_{e.pk}")) or (today if e.assessment_note else None)
                e.save(update_fields=["assessment_note", "assessed_on"])
        messages.success(request, "Assessments saved.")
        return self.back(batch)


# ------------------------------------------------------------------ enrol members into a class
from .forms import EnrolForm  # noqa: E402


class EnrolView(TabMixin, TemplateView):
    template_name = "foundation/enrol.html"
    fs_tab, url_name = "enrol", "foundation:enrol"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        batch = self.batch
        if batch:
            ctx.setdefault("form", EnrolForm(batch=batch))
            ctx.update(
                has_groups=batch.groups.exists(),
                candidate_count=ctx["form"].fields["people"].queryset.count(),
                enrolled=list(batch.enrolments.select_related("person", "group")
                              .order_by("person__first_name", "person__last_name")),
            )
        return ctx

    def post(self, request, *args, **kwargs):
        batch, post = self.batch, request.POST
        if not batch:
            return self.back()
        if post.get("action") == "remove":
            e = batch.enrolments.filter(pk=_pk(post.get("enrolment"))).select_related("person").first()
            if e:
                name = e.person.full_name
                e.delete()
                messages.success(request, f"{name} was removed from {batch.name}.")
            return self.back(batch)
        form = EnrolForm(post, batch=batch)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        group, people = form.cleaned_data["group"], form.cleaned_data["people"]
        source = post.get("source", "")
        if source not in Enrolment.Source.values:
            source = ""
        teachers = list(group.teachers.all())
        teacher = teachers[0] if len(teachers) == 1 else None
        with transaction.atomic():
            for person in people:
                Enrolment.objects.create(batch=batch, person=person, group=group, teacher=teacher,
                                         source=source)
        messages.success(request, f"{len(people)} enrolled into {group.name}.")
        return self.back(batch)
