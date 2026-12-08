from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# smallest representable amount 
PENNY = Decimal("0.01")

# values are quantised to this exponent
TWO_PLACES = Decimal("0.01")

# a single transaction may not exceed one million units of currency
MAX_AMOUNT = Decimal("1000000.00")

# rates are stored with eight decimal places
RATE_PLACES = Decimal("0.00000001")


class AmountError(ValueError):


def quantize_money(value: Decimal | int | str) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:  
        raise AmountError("Enter a valid amount.") from exc
    if not amount.is_finite():
        raise AmountError("Enter a valid amount.")
    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(RATE_PLACES, rounding=ROUND_HALF_UP)


def parse_amount(raw: str | Decimal | int) -> Decimal:

    try:
        amount = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise AmountError("Enter a valid amount.") from exc
    if not amount.is_finite():
        raise AmountError("Enter a valid amount.")
    if amount <= 0:
        raise AmountError("The amount must be greater than zero.")
    if amount != amount.quantize(TWO_PLACES):
        raise AmountError("Use at most two decimal places.")
    if amount > MAX_AMOUNT:
        raise AmountError("The amount is too large.")
    return amount.quantize(TWO_PLACES)


def format_money(amount: Decimal, currency: str) -> str:
    symbols = {"GBP": "£", "USD": "$", "EUR": "€"}
    symbol = symbols.get(currency, "")
    return f"{symbol}{amount:,.2f} {currency}"
