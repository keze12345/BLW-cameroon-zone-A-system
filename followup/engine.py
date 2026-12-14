"""Builds and maintains the follow-up list from existing data."""
from datetime import timedelta

from django.conf import settings
from django.db.models import Max, Q
from django.utils import timezone

from attendance.models import Attendance, Service
from people.models import Person
from structure.models import CellMembership

from .models import FollowUp, FollowUpLog

OPEN = FollowUp.OPEN_STATUSES


def threshold():
    return max(1, int(getattr(settings, "FOLLOWUP_ABSENT_AFTER", 2)))


def leader_map(person_ids):
    """person_id -> Person id of whoever should follow them up (cell leader,
    or the senior cell leader if the person leads the cell themselves)."""
    out = {}
    qs = CellMembership.objects.filter(person_id__in=person_ids).select_related("cell__senior_cell")
    for m in qs:
        cell = m.cell
        leader = cell.leader_id
        if leader == m.person_id:
            leader = cell.senior_cell.leader_id if cell.senior_cell_id else None
        out[m.person_id] = leader
    return out


def _log(fu, text):
    FollowUpLog.objects.create(followup=fu, action=FollowUpLog.Action.NOTE, note=text)


def refresh(church, today=None):
    """Open new cases, auto-close returned ones. Returns a small stats dict."""
    today = today or timezone.localdate()
    n = threshold()
    stats = {"opened": 0, "returned": 0}

    # Only count services where attendance was actually taken.
    taken_ids = Attendance.objects.filter(service__church=church).values_list("service_id", flat=True).distinct()
    services = list(Service.objects.filter(id__in=taken_ids, date__lte=today).order_by("-date"))

    # 1. Auto-close cases where the person has come back.
    for fu in FollowUp.objects.filter(church=church, status__in=OPEN).select_related("person"):
        came_back = Attendance.objects.filter(person=fu.person, service__date__gte=fu.opened_on).exists()
        if came_back:
            fu.status = FollowUp.Status.RETURNED
            fu.closed_on = today
            fu.save(update_fields=["status", "closed_on"])
            _log(fu, "Came back - attended a service.")
            stats["returned"] += 1
        elif fu.person.status == Person.Status.INACTIVE:
            fu.status = FollowUp.Status.CLOSED
            fu.closed_on = today
            fu.save(update_fields=["status", "closed_on"])
            _log(fu, "Closed - person marked inactive.")

    # 2. Who to skip: already open, or handled in the last 14 days.
    skip = set(FollowUp.objects.filter(church=church, status__in=OPEN).values_list("person_id", flat=True))
    skip |= set(
        FollowUp.objects.filter(church=church, closed_on__gte=today - timedelta(days=14))
        .values_list("person_id", flat=True)
    )

    new = []  # (person, reason, missed, last_seen)

    # 3a. Members absent for the last n services.
    if len(services) >= n:
        last = services[:n]
        cutoff = last[-1].date
        attended = set(Attendance.objects.filter(service__in=last).values_list("person_id", flat=True))
        cands = list(
            Person.objects.filter(
                church=church,
                status__in=[Person.Status.NEW_CONVERT, Person.Status.MEMBER, Person.Status.WORKER],
            )
            .exclude(id__in=attended | skip)
            .filter(Q(joined_on__isnull=True) | Q(joined_on__lte=cutoff))
        )
        seen = dict(
            Attendance.objects.filter(person__in=cands)
            .values_list("person_id")
            .annotate(d=Max("service__date"))
        )
        for p in cands:
            new.append((p, FollowUp.Reason.ABSENT, n, seen.get(p.id)))

    # 3b. First-timers who have not returned since their first visit.
    for p in Person.objects.filter(church=church, status=Person.Status.FIRST_TIMER).exclude(id__in=skip):
        visit = p.joined_on or p.created_at.date()
        later = [s for s in services if s.date > visit]
        if not later:
            continue
        if Attendance.objects.filter(person=p, service__date__gt=visit).exists():
            continue
        new.append((p, FollowUp.Reason.FIRST_TIMER, len(later), visit))

    leaders = leader_map([p.id for p, *_ in new])
    for p, reason, missed, last_seen in new:
        FollowUp.objects.create(
            church=church, person=p, reason=reason, missed=missed, last_seen=last_seen,
            assigned_to_id=leaders.get(p.id),
        )
        stats["opened"] += 1

    # 4. Give unassigned open cases a leader if one now exists.
    unassigned = list(FollowUp.objects.filter(church=church, status__in=OPEN, assigned_to__isnull=True))
    if unassigned:
        lm = leader_map([f.person_id for f in unassigned])
        for f in unassigned:
            if lm.get(f.person_id):
                f.assigned_to_id = lm[f.person_id]
                f.save(update_fields=["assigned_to"])

    return stats
