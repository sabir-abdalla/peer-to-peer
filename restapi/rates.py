from __future__ import annotations

from decimal import Decimal

from webapps2024.money import AmountError, parse_amount, quantize_money, quantize_rate


BASE_CURRENCY = "GBP"


RATES_PER_BASE: dict[str, Decimal] = {
    "GBP": Decimal("1.00"),
    "USD": Decimal("1.27"),
    "EUR": Decimal("1.17"),
}


SUPPORTED_CURRENCIES: tuple[str, ...] = tuple(RATES_PER_BASE)


class UnsupportedCurrency(ValueError):



def normalize_currency(code: str) -> str:
    normalized = str(code).strip().upper()
    if normalized not in RATES_PER_BASE:
        raise UnsupportedCurrency(normalized)
    return normalized


def get_rate(source: str, target: str) -> Decimal:
    source = normalize_currency(source)
    target = normalize_currency(target)
    if source == target:
        return Decimal("1.00000000")
    rate = RATES_PER_BASE[target] / RATES_PER_BASE[source]
    return quantize_rate(rate)


def convert(amount: Decimal | str | int, source: str, target: str) -> Decimal:
    try:
        parsed = parse_amount(amount)
    except AmountError:
        raise
    rate = get_rate(source, target)
    return quantize_money(parsed * rate)
