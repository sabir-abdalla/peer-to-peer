"""
The currency-conversion REST resource required by section 4.5 of the brief.

Two read-only resources expose the hard-coded exchange rates of
:mod:`restapi.rates`.  The business logic layer reaches them over HTTP through
:mod:`restapi.client`, exactly as the specification requires:

``GET /webapps2026/conversion/{currency1}/{currency2}/{amount}/``
    Convert ``amount`` of ``currency1`` into ``currency2`` and return the
    exchange rate together with the converted amount.

``GET /webapps2026/conversion/{currency1}/{currency2}/``
    Return the exchange rate only.

Amounts and rates are serialised as strings holding exact decimals
(``"127.00"`` rather than ``127.0``), because JSON numbers are binary floating
point values and money must never suffer a rounding error.  Currency codes are
matched case-insensitively and echoed back in canonical upper case.

Responses
---------
``200``
    A JSON object describing the conversion.
``400``
    An unsupported currency (with the list of supported currencies) or an
    invalid amount (not a number, zero, negative, more than two decimal places
    or larger than the permitted maximum).
``405``
    Any method other than ``GET``.

The views are marked ``csrf_exempt`` purely so that a non-``GET`` request
reaches the view and receives the specified JSON ``405`` rather than an HTML
CSRF failure page; they never mutate state, so there is nothing for CSRF to
protect.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from webapps2024.money import AmountError, parse_amount

from . import rates

#: Message returned when a method other than GET is used.
METHOD_NOT_ALLOWED_MESSAGE = "Only GET is allowed."


def _error(message: str, status: int = 400, **extra: Any) -> JsonResponse:
    """Return a JSON error response with ``message`` and any extra fields."""
    payload: dict[str, Any] = {"error": message}
    payload.update(extra)
    return JsonResponse(payload, status=status)


def _unsupported_currency(exc: rates.UnsupportedCurrency) -> JsonResponse:
    """Return the ``400`` response required for an unsupported currency."""
    return _error(
        f"Unsupported currency: {exc}.",
        supported_currencies=list(rates.SUPPORTED_CURRENCIES),
    )


def json_only_get(view: Callable[..., JsonResponse]) -> Callable[..., JsonResponse]:
    """
    Restrict ``view`` to ``GET`` requests and answer other methods with JSON.

    Django's :func:`~django.views.decorators.http.require_GET` returns an empty
    ``405``; this wrapper runs first so that HTTP clients receive the same
    ``405`` status with a machine-readable JSON body and an ``Allow: GET``
    header.
    """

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
    """
    Return the canonical codes for both currencies, or a ``400`` response.

    The two currencies are validated together so that a request naming two
    unknown codes reports the first one, consistently.
    """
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
    """
    Convert ``amount`` of ``currency1`` into ``currency2``.

    Returns ``200`` with ``currency1``, ``currency2``, ``rate``, ``amount`` and
    ``converted_amount`` (all decimal strings), or ``400`` when a currency is
    unsupported or the amount is invalid.
    """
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
    """
    Return the exchange rate from ``currency1`` to ``currency2``.

    Returns ``200`` with ``currency1``, ``currency2`` and ``rate`` (a decimal
    string), or ``400`` when either currency is unsupported.
    """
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
