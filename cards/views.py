import base64
from io import BytesIO

import qrcode
from django.conf import settings
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView
from qrcode.image.svg import SvgPathImage

from accounts.models import User
from attendance.models import Badge, new_token
from core.permissions import ChurchStaffRequiredMixin
from people.models import Person
from structure.models import Cell, CellMembership, Department, DepartmentMembership, SeniorCell


def qr_data_uri(text):
    buffer = BytesIO()
    qrcode.make(text, image_factory=SvgPathImage, border=1).save(buffer)
    return "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode()


class CardListView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "cards/list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church = self.request.user.church
        people = Person.objects.filter(church=church).exclude(status=Person.Status.INACTIVE)
        unit = self.request.GET.get("unit", "")
        kind, _, key = unit.partition(":")
        if kind == "cell" and key.isdecimal():
            people = people.filter(pk__in=CellMembership.objects.filter(cell_id=key).values("person_id"))
        elif kind == "department" and key.isdecimal():
            people = people.filter(
                pk__in=DepartmentMembership.objects.filter(department_id=key).values("person_id"))
        else:
            people = people.exclude(status=Person.Status.FIRST_TIMER)
        q = self.request.GET.get("q", "").strip()
        for term in q.split():
            people = people.filter(Q(first_name__icontains=term) | Q(last_name__icontains=term))
        ctx.update(
            people=people.select_related("badge").order_by("first_name", "last_name"),
            unit=unit, q=q,
            cells=Cell.objects.filter(church=church, is_active=True),
            departments=Department.objects.filter(church=church, is_active=True),
        )
        return ctx


class PrintView(ChurchStaffRequiredMixin, View):
    def post(self, request):
        church = request.user.church
        ids = [i for i in request.POST.getlist("person") if i.isdecimal()]
        people = list(Person.objects.filter(church=church, pk__in=ids).order_by("first_name", "last_name"))
        if not people:
            messages.warning(request, "Tick at least one person.")
            return redirect("cards:list")

        def leaders(model, field):
            return set(model.objects.filter(church=church, is_active=True).values_list(field, flat=True))

        titles = [("Senior Cell Leader", leaders(SeniorCell, "leader")),
                  ("Cell Leader", leaders(Cell, "leader")),
                  ("Department Head", leaders(Department, "head"))]
        pastors = set(Person.objects.filter(church=church, user__role=User.Role.PASTOR)
                      .values_list("pk", flat=True))
        cells = dict(CellMembership.objects.filter(person__in=people).values_list("person_id", "cell__name"))
        departments = {}
        for pk, name in DepartmentMembership.objects.filter(person__in=people).values_list(
                "person_id", "department__name"):
            departments.setdefault(pk, []).append(name)

        cards = []
        for p in people:
            badge, _ = Badge.objects.get_or_create(person=p)
            roles = [title for title, ids_ in titles if p.pk in ids_]
            if p.pk in pastors:
                roles.insert(0, "Pastor")
            url = settings.SITE_URL.rstrip("/") + reverse("attendance:scan", args=[badge.token])
            cards.append({
                "person": p,
                "member_id": f"{settings.MEMBER_ID_PREFIX}-{p.pk:04d}",
                "role": " · ".join(roles) or "Member",
                "cell": cells.get(p.pk, ""),
                "departments": ", ".join(departments.get(p.pk, [])),
                "qr": qr_data_uri(url),
            })
        return render(request, "cards/print.html", {"cards": cards, "church": church})


class ReissueView(ChurchStaffRequiredMixin, View):
    def post(self, request, pk):
        person = get_object_or_404(Person, pk=pk, church=request.user.church)
        Badge.objects.update_or_create(person=person, defaults={"token": new_token()})
        messages.success(request, f"New code for {person.full_name}. Print the card again.")
        return redirect("cards:list")
