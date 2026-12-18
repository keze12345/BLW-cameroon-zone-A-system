from django import template

from attendance.models import Service
from people.models import Person
from structure.models import Cell, Department

register = template.Library()


@register.simple_tag(takes_context=True)
def overview_stats(context):
    church = context["request"].user.church
    if not church:
        return {}
    people = Person.objects.filter(church=church)
    last = Service.objects.filter(church=church).order_by("-date", "-id").first()
    return {
        "members": people.filter(status=Person.Status.MEMBER).count(),
        "first_timers": people.filter(status=Person.Status.FIRST_TIMER).count(),
        "cells": Cell.objects.filter(church=church, is_active=True).count(),
        "departments": Department.objects.filter(church=church, is_active=True).count(),
        "last_service": last,
        "last_present": last.attendances.count() if last else 0,
    }
