from django import template

register = template.Library()


def _dig(obj, path):
    for part in str(path).split("."):
        obj = obj.get(part) if isinstance(obj, dict) else getattr(obj, part, None)
        if obj is None:
            return None
    return obj


@register.filter
def sum_attr(items, path):
    """{{ rows|sum_attr:"n" }} adds up a field across a list of objects or dicts."""
    return sum(int(_dig(i, path) or 0) for i in (items or []))


@register.filter
def count_attr(items, path):
    """{{ rows|count_attr:"t.approved" }} counts the items where the field is true."""
    return sum(1 for i in (items or []) if _dig(i, path))
