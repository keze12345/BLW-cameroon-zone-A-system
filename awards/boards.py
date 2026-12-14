"""Award leaderboards for a local church, worked out on the fly from recorded data.
Nothing is stored, so there is nothing to keep in sync."""
import calendar
import datetime
from collections import Counter

from django.db.models import Avg, Count, Sum

from attendance.models import Attendance, Service
from cellreports.models import CellReport
from foundation.models import Enrolment
from partnership.models import Arm, Partnership
from people.models import Person
from structure.models import DepartmentMembership
from structure.models import Department

LIMIT = 5
TOP_PARTNERS = 10

# Cell of the Year: points per item reported. Change these to match your criteria.
WEIGHTS = {"saved": 5, "first_timers": 3, "filled": 2, "attendance": 1, "reports": 2}
WEIGHT_NOTE = ("Cell points: 5 per soul saved, 3 per first-timer, 2 per person filled with the "
               "Holy Ghost, 1 per person attending, 2 per report filed.")


def span(year, month):
    """month 0 = the whole year."""
    if month:
        return datetime.date(year, month, 1), datetime.date(year, month, calendar.monthrange(year, month)[1])
    return datetime.date(year, 1, 1), datetime.date(year, 12, 31)


def _table(heading, rows, unit):
    return {"heading": heading, "rows": [(n, v) for n, v in rows if v], "unit": unit}


def _pname(first, last):
    return f"{first or ''} {last or ''}".strip()


# ---------- local partnership ----------
def _units(qs, field):
    rows = (qs.filter(**{f"{field}__isnull": False}).values(f"{field}__name")
              .annotate(t=Sum("amount")).order_by("-t", f"{field}__name")[:LIMIT])
    return [(r[f"{field}__name"], r["t"]) for r in rows]


def _people(qs):
    rows = (qs.filter(person__isnull=False)
              .values("person_id", "person__first_name", "person__last_name")
              .annotate(t=Sum("amount")).order_by("-t", "person__last_name", "person_id")[:TOP_PARTNERS])
    return [(_pname(r["person__first_name"], r["person__last_name"]), r["t"]) for r in rows]


def partnership_cards(church, start, end):
    base = Partnership.objects.filter(church=church, date__range=(start, end))

    def card(title, qs):
        return {"section": "Local partnership", "title": title, "tables": [
            _table("Top partners (individuals)", _people(qs), "FCFA"),
            _table("Top partnering cells", _units(qs, "cell"), "FCFA"),
            _table("Top partnering departments", _units(qs, "department"), "FCFA")]}

    cards = [card("All ministry arms combined", base)]
    for arm in Arm.objects.filter(is_active=True):
        qs = base.filter(arm=arm)
        if qs.exists():
            cards.append(card(arm.name, qs))
    return cards


# ---------- cell ministry ----------
def _reports(church, start, end):
    return CellReport.objects.filter(
        church=church, date__range=(start, end),
        status__in=[CellReport.Status.SUBMITTED, CellReport.Status.REVIEWED])


def cell_scores(church, start, end):
    rows = (_reports(church, start, end)
            .values("cell_id", "cell__name", "cell__leader__first_name", "cell__leader__last_name")
            .annotate(x_saved=Sum("saved"), x_ft=Sum("first_timers"), x_hg=Sum("filled_with_holy_ghost"),
                      x_att=Sum("total_attendance"), x_n=Count("id")))
    out = []
    for r in rows:
        score = (r["x_saved"] * WEIGHTS["saved"] + r["x_ft"] * WEIGHTS["first_timers"]
                 + r["x_hg"] * WEIGHTS["filled"] + r["x_att"] * WEIGHTS["attendance"]
                 + r["x_n"] * WEIGHTS["reports"])
        leader = _pname(r["cell__leader__first_name"], r["cell__leader__last_name"]) or "No leader set"
        out.append({"cell": r["cell__name"], "leader": leader, "score": score,
                    "saved": r["x_saved"], "att": r["x_att"]})
    out.sort(key=lambda d: (-d["score"], d["cell"]))
    return out[:LIMIT]


def _avg_attendance(church, start, end):
    rows = _reports(church, start, end).values("cell_id", "cell__name").annotate(a=Avg("total_attendance"))
    return {r["cell_id"]: (r["cell__name"], r["a"] or 0) for r in rows}


def cell_cards(church, start, end):
    scores = cell_scores(church, start, end)
    days = (end - start).days + 1
    pend = start - datetime.timedelta(days=1)
    pstart = pend - datetime.timedelta(days=days - 1)
    cur, prev = _avg_attendance(church, start, end), _avg_attendance(church, pstart, pend)
    growth = sorted(((name, round(a - prev[cid][1])) for cid, (name, a) in cur.items()
                     if cid in prev and a - prev[cid][1] >= 0.5), key=lambda x: (-x[1], x[0]))[:LIMIT]

    grads = (Enrolment.objects.filter(batch__church=church, status=Enrolment.Status.GRADUATED,
                                      graduated_on__range=(start, end), batch__teacher__isnull=False)
             .values("batch__teacher_id", "batch__teacher__first_name", "batch__teacher__last_name")
             .annotate(n=Count("id")).order_by("-n", "batch__teacher__last_name", "batch__teacher_id")[:LIMIT])

    return [{"section": "Cell ministry and evangelism", "title": "Cells", "note": WEIGHT_NOTE, "tables": [
        _table("Cell of the Year",
               [(f'{d["cell"]} ({d["saved"]} saved, {d["att"]} attendance)', d["score"]) for d in scores],
               "points"),
        _table("Cell Leader of the Year",
               [(f'{d["leader"]}, {d["cell"]}', d["score"]) for d in scores], "points"),
        _table("Fastest growing cell (rise in average attendance)", growth, "more people"),
    ]}, {"section": "Cell ministry and evangelism", "title": "Foundation School", "tables": [
        _table("Top Foundation School teacher (graduates in this period)",
               [(_pname(r["batch__teacher__first_name"], r["batch__teacher__last_name"]), r["n"])
                for r in grads], "graduates")]}]


# ---------- departments ----------
def department_cards(church, start, end):
    services = Service.objects.filter(church=church, date__range=(start, end))
    n_services = services.count()
    ranked = []
    if n_services:
        for d in Department.objects.filter(church=church, is_active=True).select_related("head"):
            ids = set(DepartmentMembership.objects.filter(department=d).values_list("person_id", flat=True))
            if d.head_id:
                ids.add(d.head_id)
            if not ids:
                continue
            present = Attendance.objects.filter(service__in=services, person_id__in=ids).count()
            ranked.append((d, round(100 * present / (len(ids) * n_services))))
        ranked.sort(key=lambda x: (-x[1], x[0].name))
        ranked = ranked[:LIMIT]
    return [{"section": "Service departments", "title": "Departments", "tables": [
        _table("Department of the Year (members' service attendance)",
               [(d.name, rate) for d, rate in ranked], "% attendance"),
        _table("Departmental Head of the Year (heads of the top departments)",
               [(f"{d.head.full_name}, {d.name}" if d.head_id else d.name, rate) for d, rate in ranked],
               "% attendance"),
    ]}]


# ---------- members ----------
def people_cards(church, start, end):
    att = (Attendance.objects.filter(service__church=church, service__date__range=(start, end))
           .values("person_id", "person__first_name", "person__last_name")
           .annotate(n=Count("id")).order_by("-n", "person__last_name", "person_id")[:LIMIT])
    names = (Person.objects.filter(church=church, joined_on__range=(start, end))
             .exclude(invited_by="").values_list("invited_by", flat=True))
    tally, shown = Counter(), {}
    for raw in names:
        clean = " ".join(str(raw).split())
        key = clean.casefold()
        if key:
            tally[key] += 1
            shown.setdefault(key, clean.title())
    invited = [(shown[k], n) for k, n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))[:LIMIT]]
    return [{"section": "Members", "title": "Member awards", "tables": [
        _table("Most faithful in service attendance",
               [(_pname(r["person__first_name"], r["person__last_name"]), r["n"]) for r in att], "services"),
        _table("Brought the most new people", invited, "new people"),
    ]}]


def all_cards(church, start, end):
    return (cell_cards(church, start, end) + partnership_cards(church, start, end)
            + department_cards(church, start, end) + people_cards(church, start, end))
