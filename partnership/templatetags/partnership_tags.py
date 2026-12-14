from django import template

from ..access import Scope

register = template.Library()


@register.filter
def uses_partnership(user):
    return Scope(user).allowed


@register.filter
def is_leader(user):
    scope = Scope(user)
    return bool(scope.church) and scope.is_head
