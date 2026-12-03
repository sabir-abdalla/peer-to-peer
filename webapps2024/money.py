"""
Exact monetary arithmetic helpers.

All amounts in the service are :class:`decimal.Decimal` values with two
decimal places.  Floats are never used for money, which avoids the rounding
errors that would otherwise corrupt balances and make the ledger disagree with
the sum of its transactions.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

#: Smallest representable amount (one penny).
PENNY = Decimal("0.01")

#: Values are quantised to this exponent.
TWO_PLACES = Decimal("0.01")

#: A single transaction may not exceed one million units of currency.
MAX_AMOUNT = Decimal("1000000.00")

#: Rates are stored with eight decimal places.
RATE_PLACES = Decimal("0.00000001")


class AmountError(ValueError):
    """Raised when a value cannot be interpreted as a valid amount of money."""


def quantize_money(value: Decimal | int | str) -> Decimal:
    """Round ``value`` to two decimal places using commercial rounding."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:  # pragma: no cover - defensive
        raise AmountError("Enter a valid amount.") from exc
    if not amount.is_finite():
        raise AmountError("Enter a valid amount.")
    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal | int | str) -> Decimal:
    """Round an exchange rate to eight decimal places."""
    return Decimal(str(value)).quantize(RATE_PLACES, rounding=ROUND_HALF_UP)


def parse_amount(raw: str | Decimal | int) -> Decimal:
    """
    Convert ``raw`` into a positive, two-decimal :class:`Decimal`.

    Raises:
        AmountError: if the value is not a number, is zero/negative, has more
            than two decimal places, or exceeds :data:`MAX_AMOUNT`.
    """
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
    """Return a human readable ``£1,234.56 GBP`` style string."""
    symbols = {"GBP": "£", "USD": "$", "EUR": "€"}
    symbol = symbols.get(currency, "")
    return f"{symbol}{amount:,.2f} {currency}"
