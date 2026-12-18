from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from people.models import Person

from .dashboard import pastor_dashboard
from .permissions import is_church_staff, is_overseer


def _greeting():
    hour = timezone.localtime().hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def _stats(church):
    people = Person.objects.filter(church=church)
    counts = dict(people.order_by().values_list("status").annotate(n=Count("id")))
    today = timezone.localdate()
    active = sum(n for status, n in counts.items() if status != Person.Status.INACTIVE)
    joined = (
        people.exclude(status=Person.Status.INACTIVE)
        .filter(joined_on__year=today.year, joined_on__month=today.month)
        .count()
    )
    url = reverse("people:list")
    return [
        {"label": "People", "value": active, "url": url, "hint": f"{joined} joined this month"},
        {"label": "First-timers", "value": counts.get("first_timer", 0), "url": f"{url}?status=first_timer"},
        {"label": "New converts", "value": counts.get("new_convert", 0), "url": f"{url}?status=new_convert"},
        {"label": "Members", "value": counts.get("member", 0), "url": f"{url}?status=member"},
        {"label": "Workers", "value": counts.get("worker", 0), "url": f"{url}?status=worker"},
    ]


DONUT = [("first_timer", "First-timers", "#c9972b"), ("new_convert", "New converts", "#e8470c"),
         ("member", "Members", "#a8191a"), ("worker", "Workers", "#1f4e79")]


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _donut(church):
    counts = dict(Person.objects.filter(church=church).order_by().values_list("status").annotate(n=Count("id")))
    total = sum(counts.get(k, 0) for k, _, _ in DONUT)
    segs, used = [], 0.0
    for key, label, color in DONUT:
        n = counts.get(key, 0)
        pct = n * 100 / total if total else 0
        segs.append({"label": label, "color": color, "n": n, "pct": round(pct),
                     "dash": f"{pct:.2f} {100 - pct:.2f}", "offset": f"{25 - used:.2f}"})
        used += pct
    return {"total": total, "segs": segs}


def _trend(dash):
    att = _g(dash, "att")
    items = list(_g(att, "trend", []) or []) if att else []
    n = len(items)
    pts = []
    for i, it in enumerate(items):
        x = 30 + (i * 240 / (n - 1) if n > 1 else 120)
        pct = float(_g(it, "pct", 0) or 0)
        d = _g(it, "date")
        pts.append({"x": round(x, 1), "y": round(105 - pct * 0.8, 1), "count": _g(it, "count", 0),
                    "label": d.strftime("%d %b").lstrip("0") if hasattr(d, "strftime") else ""})
    line = " ".join(f"{q['x']},{q['y']}" for q in pts)
    area = f"{pts[0]['x']},105 {line} {pts[-1]['x']},105" if pts else ""
    return {"pts": pts, "line": line, "area": area}


def _scope_cards(user):
    """Metric cards for people who are not church staff, based on what they lead or handle."""
    from finance.access import can_use_finance
    from finance.models import Transaction
    from partnership.access import Scope
    from structure.models import CellMembership, DepartmentMembership

    cards = []
    scope = Scope(user)
    if scope.church and scope.is_head:
        in_cells = CellMembership.objects.filter(cell__in=scope.cells).values("person_id")
        in_depts = DepartmentMembership.objects.filter(department__in=scope.departments).values("person_id")
        members = (Person.objects.filter(church=scope.church).filter(Q(pk__in=in_cells) | Q(pk__in=in_depts))
                   .exclude(status=Person.Status.INACTIVE).count())
        units = scope.cells.count() + scope.departments.count()
        cards += [
            {"label": "My members", "value": members, "hint": "in the groups I lead", "icon": "users",
             "tone": "blue", "url": reverse("leaders:members")},
            {"label": "Groups I lead", "value": units, "hint": "cells and departments", "icon": "layers",
             "tone": "purple", "url": reverse("leaders:members")},
        ]
    if user.church_id and can_use_finance(user):
        today = timezone.localdate()
        entries = Transaction.objects.filter(church=user.church)
        waiting = entries.filter(status="draft").count()
        month = sum(t.amount for t in entries.filter(status="approved", category__kind="income",
                                                     date__year=today.year, date__month=today.month))
        cards += [
            {"label": "Waiting for approval", "value": waiting, "hint": "finance entries", "icon": "clipboard",
             "tone": "orange", "url": reverse("finance:list") + "?status=draft"},
            {"label": "Approved this month", "value": f"{month:,}".replace(",", " "), "hint": "FCFA income",
             "icon": "briefcase", "tone": "green", "url": reverse("finance:summary")},
        ]
    return cards


@login_required
def home(request):
    if is_overseer(request.user):
        return redirect("zone_dashboard")
    context = {"greeting": _greeting()}
    if is_church_staff(request.user):
        church = request.user.church
        context["stats"] = _stats(church)
        context["recent_people"] = Person.objects.filter(church=church).order_by("-created_at")[:6]
        context["dash"] = pastor_dashboard(church)
        context["donut"] = _donut(church)
        context["trend"] = _trend(context["dash"])
    else:
        context["cards"] = _scope_cards(request.user)
    return render(request, "core/home.html", context)
