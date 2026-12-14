import calendar
from datetime import date
from urllib.parse import quote

from django.db.models import Q
from django.utils import timezone
from django.views.generic import TemplateView

from followup.views import FollowMixin
from people.models import Person, intl_digits
from structure.models import CellMembership


def on_year(dob, year):
    try:
        return dob.replace(year=year)
    except ValueError:  # 29 Feb in a non-leap year
        return date(year, 2, 28)


def wish_link(p, church):
    number = p.whatsapp or p.phone
    if not number:
        return ""
    try:
        digits = intl_digits(number)
    except Exception:
        return ""
    if not digits:
        return ""
    text = (f"Happy birthday, {p.first_name}! Wishing you a wonderful new year of life, "
            f"filled with God's grace and favour. With love from all of us at {church.name}.")
    return f"https://wa.me/{digits}?text={quote(text)}"


def people_qs(access):
    qs = (Person.objects.filter(church=access.church, date_of_birth__isnull=False)
          .exclude(status=Person.Status.INACTIVE))
    if access.is_admin:
        return qs
    if not access.person:
        return qs.none()
    pid = access.person.id
    mine = CellMembership.objects.filter(
        Q(cell__leader_id=pid) | Q(cell__senior_cell__leader_id=pid)
    ).values_list("person_id", flat=True)
    return qs.filter(id__in=mine)


class BirthdayView(FollowMixin, TemplateView):
    template_name = "birthdays/list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        today = timezone.localdate()
        church = self.access.church
        try:
            month = int(self.request.GET.get("month", today.month))
        except ValueError:
            month = today.month
        if not 1 <= month <= 12:
            month = today.month

        people = list(people_qs(self.access))
        cells = dict(
            CellMembership.objects.filter(person_id__in=[p.id for p in people])
            .values_list("person_id", "cell__name")
        )

        def item(p, when):
            return {
                "person": p, "date": when, "turning": when.year - p.date_of_birth.year,
                "today": when == today, "passed": when < today,
                "cell": cells.get(p.id, ""), "wa": wish_link(p, church),
            }

        month_items = sorted(
            (item(p, on_year(p.date_of_birth, today.year)) for p in people if p.date_of_birth.month == month),
            key=lambda r: (r["date"], r["person"].first_name),
        )

        upcoming = []
        for p in people:
            nxt = on_year(p.date_of_birth, today.year)
            if nxt < today:
                nxt = on_year(p.date_of_birth, today.year + 1)
            if (nxt - today).days < 7:
                upcoming.append(item(p, nxt))
        upcoming.sort(key=lambda r: (r["date"], r["person"].first_name))

        ctx.update(
            month=month,
            month_name=calendar.month_name[month],
            months=[(i, calendar.month_name[i]) for i in range(1, 13)],
            month_items=month_items,
            upcoming=upcoming,
            today_count=sum(1 for u in upcoming if u["today"]),
            year=today.year,
        )
        return ctx
