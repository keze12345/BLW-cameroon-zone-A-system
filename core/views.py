from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from people.models import Person

from .dashboard import pastor_dashboard
from .permissions import is_church_staff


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


@login_required
def home(request):
    context = {"greeting": _greeting()}
    if is_church_staff(request.user):
        church = request.user.church
        context["stats"] = _stats(church)
        context["recent_people"] = Person.objects.filter(church=church).order_by("-created_at")[:6]
        context["dash"] = pastor_dashboard(church)
    return render(request, "core/home.html", context)
