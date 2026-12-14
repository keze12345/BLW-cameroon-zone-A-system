from django import template

from followup.access import FollowAccess

register = template.Library()


@register.filter
def uses_followup(user):
    return bool(user.is_authenticated and FollowAccess(user).allowed)
