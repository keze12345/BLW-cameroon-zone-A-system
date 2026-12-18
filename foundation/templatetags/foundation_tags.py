from django import template

from foundation.access import Access

register = template.Library()
register.filter("uses_foundation", lambda user: user.is_authenticated and Access(user).allowed)
register.filter("is_foundation_admin", lambda user: user.is_authenticated and Access(user).is_admin)
