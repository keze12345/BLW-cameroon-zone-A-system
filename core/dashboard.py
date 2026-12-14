"""Numbers for the pastor's home dashboard. Reuses data from the other apps."""
from datetime import date, timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from attendance.models import Service
from baptism.models import Baptism
from cellreports.models import CellReport
from followup.engine import refresh
from followup.models import FollowUp
from foundation.models import Batch, Enrolment
from people.models import Person
from structure.models import Cell


def _attendance(church, today):
    services = list(
        Service.objects.filter(church=church, date__lte=today)
        .annotate(count=Count("attendances")).filter(count__gt=0)
        .order_by("-date", "-id")[:8]
    )
    if not services:
        return None
    last = services[0]
    prev = services[1:5]
    avg = round(sum(s.count for s in prev) / len(prev)) if prev else None
    trend = services[::-1]
    top = max(s.count for s in trend)
    for s in trend:
        s.pct = round(s.count * 100 / top)
    return {
        "last": last,
        "average": avg,
        "delta": (last.count - avg) if avg is not None else None,
        "trend": trend,
    }


def _birthdays(church, today, days=7):
    out = []
    people = (Person.objects.filter(church=church, date_of_birth__isnull=False)
              .exclude(status=Person.Status.INACTIVE))
    for p in people:
        dob = p.date_of_birth
        try:
            nxt = dob.replace(year=today.year)
        except ValueError:  # 29 Feb
            nxt = date(today.year, 3, 1)
        if nxt < today:
            try:
                nxt = dob.replace(year=today.year + 1)
            except ValueError:
                nxt = date(today.year + 1, 3, 1)
        if (nxt - today).days < days:
            out.append({"person": p, "date": nxt, "turning": nxt.year - dob.year, "today": nxt == today})
    out.sort(key=lambda r: r["date"])
    return out[:10]


def pastor_dashboard(church, today=None):
    today = today or timezone.localdate()
    refresh(church)  # keep follow-up counts current

    month_start = today.replace(day=1)
    monday = today - timedelta(days=today.weekday())
    last_start, last_end = monday - timedelta(days=7), monday - timedelta(days=1)

    filed = CellReport.objects.filter(church=church).exclude(status=CellReport.Status.DRAFT)
    saved_month = filed.filter(date__gte=month_start, date__lte=today).aggregate(n=Sum("saved"))["n"] or 0
    reported = set(filed.filter(date__range=(last_start, last_end)).values_list("cell_id", flat=True))
    cells = Cell.objects.filter(church=church, is_active=True).select_related("leader").order_by("name")
    missing = [c for c in cells if c.id not in reported]

    open_fu = FollowUp.objects.filter(church=church, status__in=FollowUp.OPEN_STATUSES)

    batches = []
    for b in Batch.objects.filter(church=church, enrolments__status=Enrolment.Status.ONGOING).distinct()[:4]:
        batches.append({
            "batch": b,
            "ongoing": b.enrolments.filter(status=Enrolment.Status.ONGOING).count(),
            "graduated": b.enrolments.filter(status=Enrolment.Status.GRADUATED).count(),
        })

    return {
        "att": _attendance(church, today),
        "new_people": Person.objects.filter(church=church, joined_on__gte=today - timedelta(days=7)).count(),
        "saved_month": saved_month,
        "baptised_month": Baptism.objects.filter(
            church=church, status=Baptism.Status.BAPTISED, date__gte=month_start, date__lte=today).count(),
        "baptism_upcoming": Baptism.objects.filter(
            church=church, status=Baptism.Status.SCHEDULED, date__gte=today).count(),
        "followup_open": open_fu.count(),
        "followup_todo": open_fu.filter(status=FollowUp.Status.TODO).count(),
        "awaiting_approval": CellReport.objects.filter(
            church=church, status=CellReport.Status.SUBMITTED).count(),
        "missing_cells": missing,
        "cells_total": len(cells),
        "week_label": f"{last_start.day} {last_start:%b} to {last_end.day} {last_end:%b}",
        "batches": batches,
        "graduated_month": Enrolment.objects.filter(
            batch__church=church, status=Enrolment.Status.GRADUATED, graduated_on__gte=month_start).count(),
        "birthdays": _birthdays(church, today),
    }
