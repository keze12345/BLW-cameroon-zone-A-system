"""Zonal awards: campuses ranked on figures the zone is allowed to see. Nothing is stored."""
from django.db.models import Count, Sum
from django.utils import timezone
from django.views.generic import TemplateView

from awards.boards import span
from awards.views import MONTHS, _params

from .permissions import OverseerRequiredMixin, visible_churches

LIMIT = 5


def _table(heading, rows, unit):
    return {"heading": heading, "rows": [(n, v) for n, v in rows if v], "unit": unit}


def _rank(qs, name_field, agg):
    rows = qs.order_by().values(name_field).annotate(t=agg).order_by("-t", name_field)[:LIMIT]
    return [(r[name_field], r["t"]) for r in rows]


def zone_cards(user, start, end):
    from attendance.models import Attendance
    from baptism.models import Baptism
    from cellreports.models import CellReport
    from foundation.models import Enrolment
    from partnership.models import Arm, Partnership
    from people.models import Person

    churches = visible_churches(user)
    partner = Partnership.objects.filter(church__in=churches, date__range=(start, end))
    reports = CellReport.objects.filter(church__in=churches, date__range=(start, end),
                                        status__in=["submitted", "reviewed"])
    cards = [{"section": "Partnership", "title": "Top partnering campus", "tables": [
        _table("All ministry arms combined", _rank(partner, "church__name", Sum("amount")), "FCFA")]
        + [_table(arm.name, _rank(partner.filter(arm=arm), "church__name", Sum("amount")), "FCFA")
           for arm in Arm.objects.filter(is_active=True) if partner.filter(arm=arm).exists()]}]
    cards.append({"section": "Church growth and soul winning", "title": "Campus awards", "tables": [
        _table("Most souls saved", _rank(reports, "church__name", Sum("saved")), "souls"),
        _table("Most first-timers brought to cells", _rank(reports, "church__name", Sum("first_timers")), "first-timers"),
        _table("Most new members",
               _rank(Person.objects.filter(church__in=churches, joined_on__range=(start, end)),
                     "church__name", Count("id")), "new members"),
        _table("Highest total service attendance",
               _rank(Attendance.objects.filter(service__church__in=churches, service__date__range=(start, end)),
                     "service__church__name", Count("id")), "check-ins"),
        _table("Most baptised",
               _rank(Baptism.objects.filter(church__in=churches, status="baptised", date__range=(start, end)),
                     "church__name", Count("id")), "baptisms"),
        _table("Most Foundation School graduates",
               _rank(Enrolment.objects.filter(batch__church__in=churches, status="graduated",
                                              graduated_on__range=(start, end)),
                     "batch__church__name", Count("id")), "graduates"),
    ]})
    return cards


class ZoneAwardsView(OverseerRequiredMixin, TemplateView):
    template_name = "core/zone_awards.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        year, month = _params(self.request.GET)
        today = timezone.localdate()
        ctx.update(year=year, month=month, months=list(enumerate(MONTHS)),
                   years=range(today.year, today.year - 6, -1),
                   label=f"{MONTHS[month]} {year}" if month else f"{year}",
                   cards=zone_cards(self.request.user, *span(year, month)))
        return ctx
