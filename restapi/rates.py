"""
Exchange rates for the currency-conversion REST service.

The rates are deliberately hard-coded, as required by the specification: there
is no connection to any real financial data source.  ``RATES_PER_BASE`` gives
the value of one GB Pound in each supported currency, and every other rate is
derived from that table, so the service can never contain two mutually
inconsistent quotes.

The service is also imported by :mod:`restapi.client` as a fallback, which
keeps the web application usable if the HTTP service is temporarily
unreachable.
"""

from __future__ import annotations

from decimal import Decimal

from webapps2024.money import AmountError, parse_amount, quantize_money, quantize_rate

#: The currency in which the rate table is expressed.
BASE_CURRENCY = "GBP"

#: How many units of each currency one GB Pound buys.
RATES_PER_BASE: dict[str, Decimal] = {
    "GBP": Decimal("1.00"),
    "USD": Decimal("1.27"),
    "EUR": Decimal("1.17"),
}

#: Currencies the service understands.
SUPPORTED_CURRENCIES: tuple[str, ...] = tuple(RATES_PER_BASE)


class UnsupportedCurrency(ValueError):
    """Raised when a currency code is not one of :data:`SUPPORTED_CURRENCIES`."""


def normalize_currency(code: str) -> str:
    """
    Return the canonical three-letter code for ``code``.

    Raises:
        UnsupportedCurrency: if the currency is not supported.
    """
    normalized = str(code).strip().upper()
    if normalized not in RATES_PER_BASE:
        raise UnsupportedCurrency(normalized)
    return normalized


def get_rate(source: str, target: str) -> Decimal:
    """
    Return the exchange rate from ``source`` to ``target``.

    The result is rounded to eight decimal places, for example
    ``get_rate("GBP", "USD") == Decimal("1.27000000")``.
    """
    source = normalize_currency(source)
    target = normalize_currency(target)
    if source == target:
        return Decimal("1.00000000")
    rate = RATES_PER_BASE[target] / RATES_PER_BASE[source]
    return quantize_rate(rate)


def convert(amount: Decimal | str | int, source: str, target: str) -> Decimal:
    """
    Convert ``amount`` from ``source`` into ``target``.

    The converted amount is rounded to the nearest penny using commercial
    rounding.  Raises :class:`UnsupportedCurrency` for unknown currencies and
    :class:`~webapps2024.money.AmountError` for invalid amounts.
    """
    try:
        parsed = parse_amount(amount)
    except AmountError:
        raise
    rate = get_rate(source, target)
    return quantize_money(parsed * rate)
