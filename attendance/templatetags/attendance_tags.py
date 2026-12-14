from django import template

from .. import access

register = template.Library()
register.filter("uses_attendance", access.uses_attendance)
