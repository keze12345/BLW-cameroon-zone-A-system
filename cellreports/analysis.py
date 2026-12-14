import calendar
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import quote

from django.db.models import Count, F, Max, Q, Sum

from people.models import intl_digits
from structure.models import Cell, SeniorCell

from .models import CellReport, ReportPartnership

FINANCE = F("offerings") + F("tithes") + F("thanksgiving") + F("seed") + F("first_fruit")
FILED = [CellReport.Status.SUBMITTED, CellReport.Status.REVIEWED]
PERIODS = [
    ("week", "This week"), ("last_week", "Last week"), ("month", "This month"),
    ("last_month", "Last month"), ("year", "This year"), ("custom", "Custom dates"),
]
KEYS = ("n", "attendance", "first", "saved", "hg", "finance", "partner")


def blank():
    return {key: 0 for key in KEYS}


def parse_date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def period_range(key, today, params):
    monday = today - timedelta(days=today.weekday())
    if key == "last_week":
        start = monday - timedelta(days=7)
        return start, start + timedelta(days=6)
    if key == "month":
        return today.replace(day=1), today.replace(day=calendar.monthrange(today.year, today.month)[1])
    if key == "last_month":
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    if key == "year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if key == "custom":
        start = parse_date(params.get("from")) or monday
        end = parse_date(params.get("to")) or today
        return (end, start) if end < start else (start, end)
    return monday, monday + timedelta(days=6)


def reminder_link(leader, start, end):
    number = intl_digits(leader.whatsapp or leader.phone) if leader else ""
    if not number:
        return ""
    text = (f"Hello {leader.first_name}, please submit your cell report for "
            f"{start:%d %b} to {end:%d %b %Y}. Thank you.")
    return f"https://wa.me/{number}?text={quote(text)}"


def analyse(params, access, today):
    church = access.church
    key = params.get("period", "week")
    if key not in dict(PERIODS):
        key = "week"
    start, end = period_range(key, today, params)

    base = access.visible
    senior_options = SeniorCell.objects.filter(
        pk__in=base.exclude(senior_cell=None).values("senior_cell_id")).order_by("name")

    cells = base
    senior = params.get("senior", "")
    if senior.isdecimal():
        cells = cells.filter(senior_cell_id=int(senior))
    cell_options = list(cells.order_by("name"))
    cell_id = params.get("cell", "")
    if cell_id.isdecimal():
        cells = cells.filter(pk=int(cell_id))
    ordered = sorted(
        cells.select_related("senior_cell__leader", "leader"),
        key=lambda c: (c.senior_cell is None, c.senior_cell.name if c.senior_cell else "", c.name))

    reports = CellReport.objects.filter(church=church, cell__in=cells, date__range=(start, end))
    filed = reports.filter(status__in=FILED)
    per_cell = {
        r["cell_id"]: r for r in filed.values("cell_id").annotate(
            n=Count("id"), attendance=Sum("total_attendance"), first=Sum("first_timers"),
            saved=Sum("saved"), hg=Sum("filled_with_holy_ghost"), finance=Sum(FINANCE), last=Max("date"))
    }
    partner = dict(
        ReportPartnership.objects.filter(report__in=filed)
        .values_list("report__cell_id").annotate(total=Sum("amount")))
    last_ever = dict(
        CellReport.objects.filter(church=church, status__in=FILED, cell__in=cells)
        .values_list("cell_id").annotate(latest=Max("date")))

    groups, missing, grand = {}, [], blank()
    for cell in ordered:
        a = per_cell.get(cell.pk, {})
        n = a.get("n", 0)
        attendance = a.get("attendance") or 0
        row = {
            "cell": cell, "leader": cell.leader, "n": n, "attendance": attendance,
            "first": a.get("first") or 0, "saved": a.get("saved") or 0, "hg": a.get("hg") or 0,
            "finance": a.get("finance") or 0, "partner": partner.get(cell.pk) or 0,
            "avg": round(attendance / n) if n else 0, "last": a.get("last"), "reported": n > 0,
        }
        head = cell.senior_cell
        group = groups.setdefault(head.pk if head else 0, {
            "name": head.name if head else "Cells without a senior cell",
            "leader": head.leader if head else None,
            "rows": [], "tot": blank(), "reported": 0,
        })
        group["rows"].append(row)
        group["reported"] += 1 if n else 0
        for k in KEYS:
            group["tot"][k] += row[k]
            grand[k] += row[k]
        if not n:
            leader = cell.leader
            missing.append({
                "cell": cell, "senior": head.name if head else "—", "leader": leader,
                "phone": (leader.phone or leader.whatsapp) if leader else "",
                "last": last_ever.get(cell.pk), "wa": reminder_link(leader, start, end),
            })
    for group in groups.values():
        n = group["tot"]["n"]
        group["tot"]["avg"] = round(group["tot"]["attendance"] / n) if n else 0

    reported = sum(g["reported"] for g in groups.values())
    kpi = {
        **grand, "reports": grand["n"], "cells": len(ordered), "reported": reported,
        "missing": len(missing),
        "avg": round(grand["attendance"] / grand["n"]) if grand["n"] else 0,
        "rate": round(reported * 100 / len(ordered)) if ordered else 0,
        "drafts": reports.filter(status=CellReport.Status.DRAFT).count() if access.is_admin else 0,
    }

    status = params.get("status", "")
    table = reports
    if status in ("submitted", "reviewed"):
        table = table.filter(status=status)
    elif status == "draft" and access.is_admin:
        table = table.filter(status=CellReport.Status.DRAFT)
    else:
        status = ""
        table = table.filter(status__in=FILED)
    q = params.get("q", "").strip()
    if q:
        hits = CellReport.objects.filter(
            Q(testimonies__icontains=q) | Q(plans__icontains=q) | Q(challenges__icontains=q)
            | Q(souls__name__icontains=q) | Q(cell__name__icontains=q)).values("pk")
        table = table.filter(pk__in=hits)
    table = (table.select_related("cell__senior_cell")
             .annotate(partner_total=Sum("partnerships__amount")).order_by("-date", "cell__name"))

    pending = list(
        CellReport.objects.filter(church=church, cell__in=cells, status=CellReport.Status.SUBMITTED)
        .select_related("cell__senior_cell", "cell__leader", "cell__senior_cell__leader")
        .order_by("date", "cell__name")[:100])

    monday = today - timedelta(days=today.weekday())
    first_week = monday - timedelta(weeks=7)
    weekly = defaultdict(int)
    for day, attendance in CellReport.objects.filter(
            church=church, cell__in=cells, status__in=FILED, date__gte=first_week
    ).values_list("date", "total_attendance"):
        weekly[day - timedelta(days=day.weekday())] += attendance
    trend = [{"week": first_week + timedelta(weeks=i),
              "total": weekly.get(first_week + timedelta(weeks=i), 0)} for i in range(8)]
    top = max((t["total"] for t in trend), default=0)
    for t in trend:
        t["pct"] = round(t["total"] * 100 / top) if top else 0

    return {
        "period": key, "periods": PERIODS, "start": start, "end": end,
        "from_value": start.isoformat(), "to_value": end.isoformat(),
        "senior": senior, "senior_options": senior_options,
        "cell": cell_id, "cell_options": cell_options,
        "status": status, "q": q,
        "groups": list(groups.values()), "missing": missing, "kpi": kpi,
        "message_ids": [m["leader"].pk for m in missing if m["leader"]],
        "table_qs": table, "table": list(table[:200]), "table_total": table.count(),
        "trend": trend, "pending": pending,
    }
