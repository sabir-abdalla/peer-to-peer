"""
Template context shared by every page.

The navigation bar shows a badge with the number of unread notifications and
pending payment requests, so those counts must be available on every rendered
page rather than only on the pages that display them.  The exchange-rate hint
shown on the payment pages is read from :mod:`restapi.rates` for the same
reason: there must be exactly one place in the system where a rate is defined,
and it is the conversion service.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from django.http import HttpRequest

from restapi.rates import RATES_PER_BASE

from .models import Notification, PaymentRequest

#: Symbols used when formatting the rate hint.
_CURRENCY_SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€"}


@lru_cache(maxsize=1)
def exchange_rate_hint() -> str:
    """
    Return a human-readable summary of the fixed rates, e.g. ``£1 = $1.27 / €1.17``.

    It is derived from the rate table that the REST conversion service itself
    uses, so the hint can never contradict the amount that is actually
    converted.  The result is cached because the table is a constant.
    """
    quoted = [
        f"{_CURRENCY_SYMBOLS.get(code, code)}{rate:.2f}"
        for code, rate in RATES_PER_BASE.items()
        if code != "GBP"
    ]
    return "£1 = " + " / ".join(quoted)


def notifications(request: HttpRequest) -> dict[str, Any]:
    """Return the unread counts and the exchange-rate hint for every page."""
    user = getattr(request, "user", None)
    context: dict[str, Any] = {"exchange_rate_hint": exchange_rate_hint()}
    if user is None or not user.is_authenticated:
        context["unread_notification_count"] = 0
        context["pending_request_count"] = 0
        return context

    context["unread_notification_count"] = Notification.objects.filter(
        user=user, is_read=False
    ).count()
    context["pending_request_count"] = PaymentRequest.objects.filter(
        target=user, status=PaymentRequest.Status.PENDING
    ).count()
    return context
