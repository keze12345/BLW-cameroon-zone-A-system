from django.db.models import Count

from people.models import Person
from structure.models import Cell, CellMembership, Department, DepartmentMembership

from .models import Service


def dashboard(church, service_id=""):
    services = Service.objects.filter(church=church).order_by("-date", "-id")
    selected = (services.filter(pk=service_id).first() if service_id.isdecimal() else None) \
        or services.filter(is_open=True).first() or services.first()

    active = Person.objects.filter(church=church).exclude(status=Person.Status.INACTIVE)
    active_ids = set(active.values_list("pk", flat=True))
    present = set(selected.attendances.values_list("person_id", flat=True)) if selected else set()

    trend = list(services.annotate(count=Count("attendances"))[:8])[::-1]
    top = max((s.count for s in trend), default=0)
    for s in trend:
        s.pct = round(s.count * 100 / top) if top else 0

    def row(name, ids, subtitle=""):
        ids = set(ids) & active_ids
        here = len(ids & present)
        return {"name": name, "subtitle": subtitle, "total": len(ids), "present": here,
                "absent": len(ids) - here, "pct": round(here * 100 / len(ids)) if ids else 0}

    cells = (Cell.objects.filter(church=church, is_active=True)
             .select_related("senior_cell").order_by("senior_cell__name", "name"))
    departments = Department.objects.filter(church=church, is_active=True).order_by("name")

    return {
        "selected": selected,
        "choices": services[:30],
        "trend": trend,
        "present": len(present),
        "absent": len(active_ids - present) if selected else 0,
        "rate": round(len(present & active_ids) * 100 / len(active_ids)) if active_ids else 0,
        "average": round(sum(s.count for s in trend) / len(trend)) if trend else 0,
        "first_timers": active.filter(pk__in=present, status=Person.Status.FIRST_TIMER).count(),
        "cell_rows": [
            row(c.name, CellMembership.objects.filter(cell=c).values_list("person_id", flat=True),
                c.senior_cell.name if c.senior_cell else "—")
            for c in cells
        ],
        "dept_rows": [
            row(d.name, DepartmentMembership.objects.filter(department=d).values_list("person_id", flat=True))
            for d in departments
        ],
    }
