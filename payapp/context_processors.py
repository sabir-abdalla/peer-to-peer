from __future__ import annotations

from functools import lru_cache
from typing import Any

from django.http import HttpRequest

from restapi.rates import RATES_PER_BASE

from .models import Notification, PaymentRequest

_CURRENCY_SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€"}


@lru_cache(maxsize=1)
def exchange_rate_hint() -> str:
    quoted = [
        f"{_CURRENCY_SYMBOLS.get(code, code)}{rate:.2f}"
        for code, rate in RATES_PER_BASE.items()
        if code != "GBP"
    ]
    return "£1 = " + " / ".join(quoted)


def notifications(request: HttpRequest) -> dict[str, Any]:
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
