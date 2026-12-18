"""Zone screens for overseers: compare the churches below them and create new ones."""
from django import forms
from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import FormView, TemplateView, View

from accounts.models import User

from .models import Church
from .permissions import OverseerRequiredMixin, visible_churches


def _count(qs, key="church_id"):
    return dict(qs.order_by().values_list(key).annotate(n=Count("pk")))


def church_rows(user):
    """One row of figures per local church the user may see."""
    from cellreports.models import CellReport
    from finance.models import Transaction
    from people.models import Person
    from structure.models import Cell, SeniorCell

    churches = list(visible_churches(user).order_by("name"))
    ids = [c.pk for c in churches]
    today = timezone.localdate()
    people = Person.objects.filter(church_id__in=ids)
    people_n = _count(people.exclude(status=Person.Status.INACTIVE))
    first_n = _count(people.filter(status="first_timer"))
    cells_n = _count(Cell.objects.filter(church_id__in=ids, is_active=True))
    senior_n = _count(SeniorCell.objects.filter(church_id__in=ids, is_active=True))
    reports_n = _count(CellReport.objects.filter(
        church_id__in=ids, date__year=today.year, date__month=today.month).exclude(status="draft"))
    income = dict(Transaction.objects.filter(
        church_id__in=ids, status="approved", category__kind="income",
        date__year=today.year, date__month=today.month,
    ).order_by().values_list("church_id").annotate(t=Sum("amount")))
    money_n = _count(Transaction.objects.filter(church_id__in=ids, status="draft"))
    waiting_n = _count(CellReport.objects.filter(church_id__in=ids, status="submitted"))
    pastors = {}
    for u in User.objects.filter(church_id__in=ids, role=User.Role.PASTOR):
        pastors.setdefault(u.church_id, []).append(u.get_full_name() or u.username)
    rows = [{
        "church": c, "pastors": ", ".join(pastors.get(c.pk, [])) or "No pastor login",
        "people": people_n.get(c.pk, 0), "first": first_n.get(c.pk, 0),
        "seniors": senior_n.get(c.pk, 0), "cells": cells_n.get(c.pk, 0),
        "reports": reports_n.get(c.pk, 0), "income": income.get(c.pk, 0),
        "money_waiting": money_n.get(c.pk, 0), "reports_waiting": waiting_n.get(c.pk, 0),
    } for c in churches]
    totals = {k: sum(r[k] for r in rows)
              for k in ("people", "first", "seniors", "cells", "reports", "income", "money_waiting", "reports_waiting")}
    return rows, totals


def zone_alerts(rows):
    """What needs a zonal decision, church by church."""
    out = []
    for r in rows:
        c = r["church"]
        if r["pastors"] == "No pastor login":
            out.append({"church": c, "text": "has no pastor login yet"})
        if r["cells"] and not r["reports"]:
            out.append({"church": c, "text": "has not submitted any cell report this month"})
        if r["reports_waiting"]:
            out.append({"church": c, "text": f"has {r['reports_waiting']} cell report(s) waiting for approval"})
        if r["money_waiting"]:
            out.append({"church": c, "text": f"has {r['money_waiting']} finance entr{'y' if r['money_waiting'] == 1 else 'ies'} waiting for approval"})
    return out


class ZoneDashboardView(OverseerRequiredMixin, TemplateView):
    template_name = "core/zone_dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["rows"], ctx["totals"] = church_rows(self.request.user)
        ctx["node"] = self.request.user.church
        ctx["month"] = timezone.localdate()
        ctx["alerts"] = zone_alerts(ctx["rows"])
        ctx["login_count"] = User.objects.filter(
            church__in=[r["church"] for r in ctx["rows"]], role__in=("pastor", "secretary")).count()
        return ctx


class ChurchForm(forms.Form):
    name = forms.CharField(label="Church name", max_length=150)
    city = forms.CharField(max_length=100, required=False)
    pastor_username = forms.CharField(label="Pastor's username", max_length=150)
    pastor_password = forms.CharField(label="Pastor's password", widget=forms.PasswordInput)

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Church.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("A church with this name already exists.")
        return name

    def clean_pastor_username(self):
        username = self.cleaned_data["pastor_username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is taken.")
        return username

    def clean_pastor_password(self):
        validate_password(self.cleaned_data["pastor_password"])
        return self.cleaned_data["pastor_password"]


class ZoneChurchesView(OverseerRequiredMixin, FormView):
    template_name = "core/zone_churches.html"
    form_class = ChurchForm
    success_url = reverse_lazy("zone_churches")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["rows"], _ = church_rows(self.request.user)
        ctx["node"] = self.request.user.church
        return ctx

    def form_valid(self, form):
        node = self.request.user.church
        if node.level == Church.Level.CHURCH:
            messages.error(self.request, "Attach this login to the zone or a group before creating churches.")
            return redirect("zone_churches")
        d = form.cleaned_data
        with transaction.atomic():
            church = Church(name=d["name"], city=d["city"], level=Church.Level.CHURCH, parent=node)
            church.full_clean()
            church.save()
            User.objects.create_user(d["pastor_username"], password=d["pastor_password"],
                                     church=church, role=User.Role.PASTOR)
            from finance.services import ensure_categories
            ensure_categories(church)
        messages.success(self.request, f"{church.name} was created, with a login for its pastor.")
        return super().form_valid(form)


class ViewChurchView(OverseerRequiredMixin, View):
    def post(self, request, pk):
        church = get_object_or_404(visible_churches(request.user), pk=pk)
        request.session["view_church"] = church.pk
        return redirect("home")


class ExitViewView(OverseerRequiredMixin, View):
    def post(self, request):
        request.session.pop("view_church", None)
        return redirect("zone_dashboard")


class ZoneLoginsView(OverseerRequiredMixin, TemplateView):
    """The pastors' and secretaries' logins for every church below the overseer."""
    template_name = "core/zone_logins.html"
    ROLES = ("pastor", "secretary")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        churches = list(visible_churches(self.request.user).order_by("name"))
        by_church = {c.pk: [] for c in churches}
        for u in User.objects.filter(church__in=churches, role__in=self.ROLES).order_by("role", "username"):
            by_church[u.church_id].append(u)
        ctx["groups"] = [(c, by_church[c.pk]) for c in churches]
        ctx["roles"] = [(r, User.Role(r).label) for r in self.ROLES]
        return ctx

    def post(self, request, *args, **kwargs):
        allowed, post = visible_churches(request.user), request.POST
        action = post.get("action")

        def pk(name):
            raw = str(post.get(name, ""))
            return int(raw) if raw.isdigit() else 0

        if action == "add":
            church = get_object_or_404(allowed, pk=pk("church"))
            role, username, password = post.get("role"), post.get("username", "").strip(), post.get("password", "")
            if role not in self.ROLES or not username:
                messages.error(request, "Give the login a username and a role.")
            elif User.objects.filter(username__iexact=username).exists():
                messages.error(request, "That username is taken.")
            else:
                try:
                    validate_password(password)
                except ValidationError as error:
                    messages.error(request, " ".join(error.messages))
                else:
                    User.objects.create_user(username, password=password, church=church, role=role)
                    messages.success(request, f"Login {username} created for {church.name}.")
        else:
            target = get_object_or_404(User, pk=pk("user"), church__in=allowed, role__in=self.ROLES,
                                       is_superuser=False)
            if action == "reset":
                try:
                    validate_password(post.get("password", ""), target)
                except ValidationError as error:
                    messages.error(request, " ".join(error.messages))
                else:
                    target.set_password(post["password"])
                    target.save(update_fields=["password"])
                    messages.success(request, f"New password set for {target.username}.")
            elif action == "toggle":
                target.is_active = not target.is_active
                target.save(update_fields=["is_active"])
                state = "enabled" if target.is_active else "disabled"
                messages.success(request, f"The login {target.username} was {state}.")
        return redirect("zone_logins")
