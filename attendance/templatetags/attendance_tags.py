from django import template

from partnership.access import Scope

from .. import access
from ..ushering import can_manage_services as _can_manage
from ..ushering import is_ushering_head

register = template.Library()
register.filter("uses_attendance", access.uses_attendance)


@register.filter
def can_check_in(user):
    return bool(user.is_authenticated and user.church_id
                and (Scope(user).is_admin or access.is_usher(user) or is_ushering_head(user)))


@register.filter
def can_manage_services(user):
    return _can_manage(user)
