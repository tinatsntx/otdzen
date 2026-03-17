from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import SupportsFloat


MoneyLike = Decimal | str | int | float | SupportsFloat | None
_CENT = Decimal("0.01")


def money_decimal(value: MoneyLike) -> Decimal:
    if value is None:
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value.quantize(_CENT, rounding=ROUND_HALF_UP)
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def money_to_cents(value: MoneyLike) -> int:
    return int((money_decimal(value) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def cents_to_decimal(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(_CENT, rounding=ROUND_HALF_UP)


def cents_to_float(cents: int) -> float:
    return float(cents_to_decimal(cents))


def clamp_cents(value: int, *, lower: int, upper: int) -> int:
    return max(lower, min(value, upper))

