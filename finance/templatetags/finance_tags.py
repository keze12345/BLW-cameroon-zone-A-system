from django import template
from finance.access import can_approve, can_use_finance

register = template.Library()
register.filter("uses_finance", can_use_finance)
register.filter("approves_finance", can_approve)
