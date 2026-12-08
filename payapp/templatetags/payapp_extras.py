from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()

CURRENCY_SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€"}

STATUS_CLASSES = {
    "PENDING": "text-bg-warning",
    "PAID": "text-bg-success",
    "REJECTED": "text-bg-secondary",
    "CANCELLED": "text-bg-secondary",
}


def _as_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


@register.filter
def currency_symbol(currency):
    return CURRENCY_SYMBOLS.get(str(currency or "").upper(), "")


@register.filter
def money(value, currency="GBP"):
    amount = _as_decimal(value)
    if amount is None:
        return "—"
    return f"{currency_symbol(currency)}{amount:,.2f}"


@register.filter
def status_class(status):
    return STATUS_CLASSES.get(str(status or "").upper(), "text-bg-secondary")


@register.filter
def initials(person):
    if person is None:
        return "?"
    name = getattr(person, "full_name", None) or str(person)
    parts = [part for part in str(name).replace(".", " ").split() if part]
    if not parts:
        return "?"
    letters = [parts[0][0]]
    if len(parts) > 1:
        letters.append(parts[-1][0])
    return "".join(letters).upper()


@register.filter
def unread(notifications):
    return [item for item in notifications or [] if not getattr(item, "is_read", False)]


@register.filter
def read_items(notifications):
    return [item for item in notifications or [] if getattr(item, "is_read", False)]


@register.filter
def nav_active(view_name, targets):
    wanted = {target.strip() for target in str(targets or "").split(",")}
    return str(view_name or "") in wanted


@register.simple_tag
def currency_totals(totals):
    amounts = {}
    try:
        for code, amount in (totals or {}).items():
            amounts[str(code).upper()] = amount
    except AttributeError:  
        amounts = {}
    return [(code, amounts.get(code, 0)) for code in ("GBP", "USD", "EUR")]

