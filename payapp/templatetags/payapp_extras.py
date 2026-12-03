"""Display helpers used by the Peer-to-Peer templates.

Django's built-in filters cannot format money with a currency symbol, choose a
colour for a payment-request status, split a notification list into read and
unread items, or produce initials for an avatar, so those small, purely
presentational helpers live here.

Nothing in this module reads or writes the database and nothing returns
marked-safe HTML: whatever the filters receive is inserted by the template
engine, which applies Django's automatic escaping.  That keeps user-supplied
text (notes, names, email addresses) escaped, which is the XSS defence for the
presentation layer.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()

#: Currency code -> symbol.  The three currencies the service supports.
CURRENCY_SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€"}

#: Bootstrap 5.3 badge classes for each payment-request status.
STATUS_CLASSES = {
    "PENDING": "text-bg-warning",
    "PAID": "text-bg-success",
    "REJECTED": "text-bg-secondary",
    "CANCELLED": "text-bg-secondary",
}


def _as_decimal(value):
    """Return ``value`` as a :class:`~decimal.Decimal`, or ``None``."""
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


@register.filter
def currency_symbol(currency):
    """Return the symbol of a currency code, for example ``£`` for ``GBP``."""
    return CURRENCY_SYMBOLS.get(str(currency or "").upper(), "")


@register.filter
def money(value, currency="GBP"):
    """Format an amount for display, for example ``£1,234.56``.

    ``value`` is normally a ``Decimal`` taken straight from a model field.
    Missing or unparseable values render as an em dash so that a template never
    fails because an optional piece of context was not supplied.  The currency
    symbol is chosen from ``currency`` and the number always has two decimal
    places and thousands separators.
    """
    amount = _as_decimal(value)
    if amount is None:
        return "—"
    return f"{currency_symbol(currency)}{amount:,.2f}"


@register.filter
def status_class(status):
    """Return the Bootstrap badge class for a payment-request status."""
    return STATUS_CLASSES.get(str(status or "").upper(), "text-bg-secondary")


@register.filter
def initials(person):
    """Return up to two initials for a user object or a plain name string."""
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
    """Return only the unread items of a notification list."""
    return [item for item in notifications or [] if not getattr(item, "is_read", False)]


@register.filter
def read_items(notifications):
    """Return only the read items of a notification list."""
    return [item for item in notifications or [] if getattr(item, "is_read", False)]


@register.filter
def nav_active(view_name, targets):
    """Return ``True`` when ``view_name`` is one of the comma-separated targets.

    Used for the navigation bar's active state without repeating a long
    ``{% if %}`` chain in the layout template.
    """
    wanted = {target.strip() for target in str(targets or "").split(",")}
    return str(view_name or "") in wanted


@register.simple_tag
def currency_totals(totals):
    """Return the administrator totals as ``[(code, amount), ...]`` in a fixed order.

    The view supplies a ``{currency: total}`` dictionary.  Expanding it here
    guarantees that the overview always shows the same three tiles, in the same
    order, even when one currency has no accounts yet.
    """
    amounts = {}
    try:
        for code, amount in (totals or {}).items():
            amounts[str(code).upper()] = amount
    except AttributeError:  # pragma: no cover - defensive
        amounts = {}
    return [(code, amounts.get(code, 0)) for code in ("GBP", "USD", "EUR")]

