from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def querystring(context, **kwargs):
    """Return the current query string with the supplied keys replaced.

    Pass ``None`` or an empty string to remove a parameter, which is how
    pagination links drop a stale ``page`` value.
    """
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        if value is None or value == "":
            query.pop(key, None)
        else:
            query[key] = value
    return query.urlencode()


@register.filter
def money(value):
    try:
        return f"${Decimal(str(value)):,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        return value


@register.filter
def mul(value, arg):
    """Multiply two values, used for per-warehouse stock valuation."""
    try:
        return Decimal(str(value)) * Decimal(str(arg))
    except (InvalidOperation, TypeError, ValueError):
        return ""


@register.filter
def sub(value, arg):
    try:
        return Decimal(str(value)) - Decimal(str(arg))
    except (InvalidOperation, TypeError, ValueError):
        return ""


@register.filter
def compact_number(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return value
    if abs(number) >= 1_000_000:
        return f"{number / 1_000_000:.1f}M"
    if abs(number) >= 1_000:
        return f"{number / 1_000:.1f}k"
    return f"{number:,}"


@register.simple_tag
def page_window(page_obj, radius=2):
    """Page numbers around the current page, for compact pagination links."""
    current = page_obj.number
    total = page_obj.paginator.num_pages
    start = max(1, current - radius)
    end = min(total, current + radius)
    return range(start, end + 1)


@register.filter
def lookup(mapping, key):
    if not mapping:
        return None
    return mapping.get(key)


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None
