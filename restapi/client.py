from __future__ import annotations

import logging
import time
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

from webapps2024.money import AmountError, parse_amount, quantize_money, quantize_rate

from . import rates

logger = logging.getLogger("restapi.client")


CIRCUIT_BREAKER_SECONDS = 30.0


_service_down_until: float = 0.0


def service_base_url() -> str:
    return (getattr(settings, "CONVERSION_SERVICE_URL", "") or "").rstrip("/")


def reset_circuit_breaker() -> None:
    global _service_down_until
    _service_down_until = 0.0


def _http_get(path: str) -> dict | None:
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

    _service_down_until = 0.0
    return payload


def _decimal_from(payload: dict, key: str) -> Decimal | None:
    raw = payload.get(key)
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None


def get_rate(source: str, target: str) -> Decimal:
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
