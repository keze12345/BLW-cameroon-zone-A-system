from django import template

from .. import access

register = template.Library()
register.filter("uses_cell_reports", access.can_use_reports)
