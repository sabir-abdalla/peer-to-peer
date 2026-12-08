from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from webapps2024.money import AmountError, parse_amount

from . import rates


METHOD_NOT_ALLOWED_MESSAGE = "Only GET is allowed."


def _error(message: str, status: int = 400, **extra: Any) -> JsonResponse:
    payload: dict[str, Any] = {"error": message}
    payload.update(extra)
    return JsonResponse(payload, status=status)


def _unsupported_currency(exc: rates.UnsupportedCurrency) -> JsonResponse:
    return _error(
        f"Unsupported currency: {exc}.",
        supported_currencies=list(rates.SUPPORTED_CURRENCIES),
    )


def json_only_get(view: Callable[..., JsonResponse]) -> Callable[..., JsonResponse]:

    @wraps(view)
    def wrapper(request: HttpRequest, *args: str, **kwargs: str) -> JsonResponse:
        if request.method != "GET":
            response = _error(METHOD_NOT_ALLOWED_MESSAGE, status=405)
            response["Allow"] = "GET"
            return response
        return view(request, *args, **kwargs)

    return wrapper


def _normalized_currencies(
    currency1: str, currency2: str
) -> tuple[str, str] | JsonResponse:
    try:
        return rates.normalize_currency(currency1), rates.normalize_currency(currency2)
    except rates.UnsupportedCurrency as exc:
        return _unsupported_currency(exc)


@csrf_exempt
@json_only_get
@require_GET
def conversion(
    request: HttpRequest, currency1: str, currency2: str, amount: str
) -> JsonResponse:
    currencies = _normalized_currencies(currency1, currency2)
    if isinstance(currencies, JsonResponse):
        return currencies
    source, target = currencies

    try:
        parsed_amount = parse_amount(amount)
    except AmountError as exc:
        return _error(str(exc))

    rate = rates.get_rate(source, target)
    converted_amount = rates.convert(parsed_amount, source, target)

    return JsonResponse(
        {
            "currency1": source,
            "currency2": target,
            "rate": str(rate),
            "amount": str(parsed_amount),
            "converted_amount": str(converted_amount),
        }
    )


@csrf_exempt
@json_only_get
@require_GET
def conversion_rate(
    request: HttpRequest, currency1: str, currency2: str
) -> JsonResponse:
    currencies = _normalized_currencies(currency1, currency2)
    if isinstance(currencies, JsonResponse):
        return currencies
    source, target = currencies

    return JsonResponse(
        {
            "currency1": source,
            "currency2": target,
            "rate": str(rates.get_rate(source, target)),
        }
    )
