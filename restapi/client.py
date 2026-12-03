"""
Client used by the business logic layer to call the conversion REST service.

The specification requires the business logic to reach the currency service
"in the standard way, i.e., through HTTP", so :func:`convert_currency` performs
a real HTTP ``GET`` against
``{CONVERSION_SERVICE_URL}/conversion/{source}/{target}/{amount}/``.

Production systems must not lose the ability to take payments because a
peripheral service is down.  Therefore, if the request fails (connection
refused, timeout, non-200 response, malformed body) the client logs a warning
and answers from :mod:`restapi.rates`, which is the same hard-coded table the
service itself uses.  A short circuit breaker stops every registration from
paying the timeout while the service is known to be down.
"""

from __future__ import annotations

import logging
import time
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

from webapps2024.money import AmountError, parse_amount, quantize_money, quantize_rate

from . import rates

logger = logging.getLogger("restapi.client")

#: While the service is down, skip HTTP calls for this many seconds.
CIRCUIT_BREAKER_SECONDS = 30.0

#: Monotonic timestamp until which the service is considered unavailable.
_service_down_until: float = 0.0


def service_base_url() -> str:
    """Return the configured base URL without a trailing slash (may be empty)."""
    return (getattr(settings, "CONVERSION_SERVICE_URL", "") or "").rstrip("/")


def reset_circuit_breaker() -> None:
    """Forget that the service was unreachable (used by tests)."""
    global _service_down_until
    _service_down_until = 0.0


def _http_get(path: str) -> dict | None:
    """
    Perform a GET against the conversion service.

    Returns the decoded JSON body, or ``None`` when the service cannot be used
    (no base URL configured, circuit breaker open, transport or HTTP error, or
    a body that is not a JSON object).
    """
    global _service_down_until

    base = service_base_url()
    if not base:
        return None
    if time.monotonic() < _service_down_until:
        return None

    url = f"{base}{path}"
    timeout = getattr(settings, "CONVERSION_SERVICE_TIMEOUT", 3.0)
    try:
        response = requests.get(
            url,
            timeout=(min(1.0, timeout), timeout),
            headers={"Accept": "application/json"},
            # The development certificate is self-signed, so verification is
            # configurable (CONVERSION_SERVICE_VERIFY).  A deployment turns it
            # on and supplies a trusted CA bundle.
            verify=getattr(settings, "CONVERSION_SERVICE_VERIFY", False),
        )
    except requests.RequestException as exc:
        logger.warning("Conversion service unreachable at %s (%s); using local rates.", url, exc)
        _service_down_until = time.monotonic() + CIRCUIT_BREAKER_SECONDS
        return None

    if response.status_code != 200:
        logger.warning(
            "Conversion service returned HTTP %s for %s; using local rates.",
            response.status_code,
            url,
        )
        return None

    try:
        payload = response.json()
    except ValueError:
        logger.warning("Conversion service returned a non-JSON body for %s.", url)
        return None

    if not isinstance(payload, dict):
        logger.warning("Conversion service returned an unexpected body for %s.", url)
        return None

    # A successful call proves the service is healthy again.
    _service_down_until = 0.0
    return payload


def _decimal_from(payload: dict, key: str) -> Decimal | None:
    """Read a decimal value from a JSON payload, or ``None`` if absent/invalid."""
    raw = payload.get(key)
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None


def get_rate(source: str, target: str) -> Decimal:
    """
    Return the exchange rate from ``source`` to ``target``.

    The REST service is preferred; the local rate table is used as a fallback.
    """
    source = rates.normalize_currency(source)
    target = rates.normalize_currency(target)
    if source == target:
        return Decimal("1.00000000")

    payload = _http_get(f"/conversion/{source}/{target}/")
    if payload is not None:
        rate = _decimal_from(payload, "rate")
        if rate is not None and rate > 0:
            return quantize_rate(rate)
        logger.warning("Conversion service response lacked a usable rate: %s", payload)
    return rates.get_rate(source, target)


def convert_currency(amount, source: str, target: str) -> Decimal:
    """
    Convert ``amount`` from ``source`` to ``target``, rounded to the penny.

    Uses the HTTP service when it is available and the local table otherwise.
    """
    parsed = parse_amount(amount)
    source = rates.normalize_currency(source)
    target = rates.normalize_currency(target)
    if source == target:
        return quantize_money(parsed)

    payload = _http_get(f"/conversion/{source}/{target}/{parsed}/")
    if payload is not None:
        converted = _decimal_from(payload, "converted_amount")
        if converted is not None and converted > 0:
            return quantize_money(converted)
        logger.warning(
            "Conversion service response lacked a usable converted amount: %s", payload
        )
    return rates.convert(parsed, source, target)


__all__ = [
    "AmountError",
    "convert_currency",
    "get_rate",
    "rates",
    "reset_circuit_breaker",
    "service_base_url",
]
