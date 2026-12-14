from decimal import Decimal, InvalidOperation
from django import template
register = template.Library()

def _format(value, digits):
    return f"{Decimal(str(value)):,.{digits}f}".translate(str.maketrans(",.", ".,"))

@register.filter
def cop(value):
    if value is None or value == "":
        return "—"
    try:
        return "$ " + _format(value, 2)
    except (InvalidOperation, ValueError, TypeError):
        return value

@register.filter
def grouped(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        if isinstance(value, int):
            return _format(value, 0)
        return _format(value, 2).rstrip("0").rstrip(",")
    return value

@register.filter
def report_value(value, header):
    if "COP" in header:
        return cop(value)
    if header in ("Pedido", "Factura", "NIT", "Guía"):
        return value if value is not None else "—"
    return grouped(value)

@register.filter
def with_headers(row, headers):
    return zip(row, headers)
