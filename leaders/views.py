from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, TemplateView, UpdateView

from accounts.models import User
from partnership.access import Scope
from partnership.forms import HeadLoginForm
from people.models import Person
from structure.models import Cell, CellMembership, Department, DepartmentMembership, SeniorCell

from .forms import MemberForm

MEMBERSHIPS = {"cell": CellMembership, "department": DepartmentMembership}


class LeaderMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.scope = Scope(request.user)
        if not (self.scope.church and self.scope.is_head):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def units(self, kind):
        return {"cell": self.scope.cells, "department": self.scope.departments}[kind]

    def unit(self):
        kind = self.kwargs["kind"]
        if kind not in MEMBERSHIPS:
            raise Http404
        return kind, get_object_or_404(self.units(kind), pk=self.kwargs["pk"])

    def available(self, kind, unit):
        """People who can still be added to this unit."""
        taken = MEMBERSHIPS[kind].objects.all()
        if kind == "department":
            taken = taken.filter(department=unit)
        return (
            Person.objects.filter(church=self.scope.church)
            .exclude(status=Person.Status.INACTIVE)
            .exclude(pk__in=taken.values("person_id"))
            .order_by("first_name", "last_name")
        )


class MyMembersView(LeaderMixin, TemplateView):
    template_name = "leaders/members.html"

    def block(self, kind, unit):
        ids = MEMBERSHIPS[kind].objects.filter(**{kind: unit}).values("person_id")
        return {
            "kind": kind,
            "unit": unit,
            "parent": unit.senior_cell if kind == "cell" else None,
            "members": Person.objects.filter(pk__in=ids).order_by("first_name", "last_name"),
            "available": self.available(kind, unit),
        }

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        cells = self.scope.cells.select_related("senior_cell").order_by("senior_cell__name", "name")
        groups = [
            ("Cells", [self.block("cell", c) for c in cells]),
            ("Departments", [self.block("department", d) for d in self.scope.departments.order_by("name")]),
        ]
        ctx["groups"] = [(title, blocks) for title, blocks in groups if blocks]
        ctx["total"] = len({p.pk for _, blocks in groups for b in blocks for p in b["members"]})
        return ctx


class AddExistingView(LeaderMixin, View):
    def post(self, request, kind, pk):
        kind, unit = self.unit()
        person_id = request.POST.get("person", "")
        if not person_id.isdecimal():
            messages.warning(request, "Choose a person first.")
        else:
            person = get_object_or_404(self.available(kind, unit), pk=person_id)
            MEMBERSHIPS[kind].objects.create(**{kind: unit, "person": person})
            messages.success(request, f"{person.full_name} added to {unit.name}.")
        return redirect("leaders:members")


class RemoveMemberView(LeaderMixin, View):
    def post(self, request, kind, pk, person_pk):
        kind, unit = self.unit()
        MEMBERSHIPS[kind].objects.filter(**{kind: unit, "person_id": person_pk}).delete()
        messages.success(request, f"Removed from {unit.name}.")
        return redirect("leaders:members")


class MemberFormMixin(LeaderMixin):
    model = Person
    form_class = MemberForm
    template_name = "leaders/member_form.html"
    success_url = reverse_lazy("leaders:members")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "church": self.scope.church}


class NewMemberView(MemberFormMixin, CreateView):
    def get_context_data(self, **kwargs):
        return super().get_context_data(unit=self.unit()[1], **kwargs)

    def form_valid(self, form):
        kind, unit = self.unit()
        form.instance.status = Person.Status.MEMBER
        form.instance.created_by = self.request.user
        with transaction.atomic():
            response = super().form_valid(form)
            MEMBERSHIPS[kind].objects.create(**{kind: unit, "person": self.object})
        messages.success(self.request, f"{self.object.full_name} added to {unit.name}.")
        return response


class EditMemberView(MemberFormMixin, UpdateView):
    def get_queryset(self):
        in_cells = CellMembership.objects.filter(cell__in=self.scope.cells).values("person_id")
        in_depts = DepartmentMembership.objects.filter(
            department__in=self.scope.departments).values("person_id")
        return Person.objects.filter(
            Q(pk__in=in_cells) | Q(pk__in=in_depts), church=self.scope.church)


class LoginsView(LoginRequiredMixin, TemplateView):
    template_name = "leaders/logins.html"
    categories = (
        ("senior", "Senior cell leaders", SeniorCell, "leader"),
        ("cell", "Cell leaders", Cell, "leader"),
        ("department", "Department heads", Department, "head"),
    )

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not (request.user.is_superuser and request.user.church_id):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def sections(self):
        result = []
        for key, title, model, field in self.categories:
            units = model.objects.filter(
                church=self.request.user.church, is_active=True).order_by("name")
            result.append((key, title, [(u, getattr(u, field)) for u in units]))
        return result

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        sections = self.sections()
        leaders = {p.pk: p for _, _, rows in sections for _, p in rows if p}
        ctx.update(
            sections=sections,
            leader_count=len(leaders),
            with_login=sum(1 for p in leaders.values() if p.user),
        )
        return ctx

    def post(self, request, *args, **kwargs):
        leaders = {str(p.pk): p for _, _, rows in self.sections() for _, p in rows if p}
        person = leaders.get(request.POST.get("person"))
        if person is None:
            raise Http404
        if request.POST.get("action") == "toggle":
            user = person.user
            if user is None or user.is_superuser or user.pk == request.user.pk:
                raise PermissionDenied
            user.is_active = not user.is_active
            user.save(update_fields=["is_active"])
            state = "enabled" if user.is_active else "disabled"
            messages.success(request, f"The login for {person.full_name} was {state}.")
            return redirect("leaders:logins")
        password = request.POST.get("password", "")
        if person.user:
            if person.user.is_superuser:
                raise PermissionDenied
            try:
                validate_password(password, person.user)
            except ValidationError as error:
                messages.warning(request, " ".join(error.messages))
            else:
                person.user.set_password(password)
                person.user.save()
                messages.success(request, f"Password reset for {person.full_name}.")
        else:
            form = HeadLoginForm(request.POST)
            if form.is_valid():
                person.user = User.objects.create_user(
                    form.cleaned_data["username"], password=form.cleaned_data["password"],
                    church=request.user.church, role=User.Role.MEMBER,
                    first_name=person.first_name, last_name=person.last_name,
                )
                person.save()
                messages.success(request, f"Login created for {person.full_name}.")
            else:
                for errors in form.errors.values():
                    messages.warning(request, " ".join(errors))
        return redirect("leaders:logins")
