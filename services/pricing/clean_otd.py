from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from packages.core.enums import FeeLineType
from packages.db.models import FeeLine, Quote
from packages.schemas.core import FeeLineOut
from services.pricing.money import cents_to_float, money_to_cents


FeeLike = FeeLine | FeeLineOut


@dataclass(frozen=True)
class QuoteFinancials:
    quoted_otd_cents: int
    clean_otd_cents: int
    suspicious_fees_cents: int
    mandatory_fee_cents: int
    optional_addons_cents: int


def _line_type(fee: FeeLike) -> FeeLineType:
    raw_value = fee.line_type if hasattr(fee, "line_type") else fee.type
    if isinstance(raw_value, FeeLineType):
        return raw_value
    return FeeLineType(raw_value)


def _line_amount_cents(fee: FeeLike) -> int:
    return money_to_cents(fee.amount)


def _line_is_suspicious(fee: FeeLike) -> bool:
    return bool(getattr(fee, "is_suspicious", False))


def _line_is_mandatory(fee: FeeLike) -> bool:
    return bool(getattr(fee, "is_mandatory", True))


def compute_clean_otd(
    *,
    quoted_otd: float | int | None,
    fees: Iterable[FeeLike],
) -> QuoteFinancials:
    quoted_otd_cents = money_to_cents(quoted_otd)
    suspicious_fees_cents = 0
    optional_addons_cents = 0
    mandatory_fee_cents = 0
    conditional_rebate_cents = 0

    for fee in fees:
        amount_cents = _line_amount_cents(fee)
        line_type = _line_type(fee)
        is_suspicious = _line_is_suspicious(fee)
        is_mandatory = _line_is_mandatory(fee)

        if line_type == FeeLineType.FINANCE_CONDITION:
            suspicious_fees_cents += amount_cents
            conditional_rebate_cents += amount_cents
            continue

        if is_suspicious or (line_type == FeeLineType.ADDON and not is_mandatory):
            suspicious_fees_cents += amount_cents
            if not is_mandatory:
                optional_addons_cents += amount_cents
            else:
                mandatory_fee_cents += amount_cents
            continue

        if line_type != FeeLineType.REBATE:
            mandatory_fee_cents += amount_cents

    clean_otd_cents = max(quoted_otd_cents - optional_addons_cents + conditional_rebate_cents, 0)
    return QuoteFinancials(
        quoted_otd_cents=quoted_otd_cents,
        clean_otd_cents=clean_otd_cents,
        suspicious_fees_cents=suspicious_fees_cents,
        mandatory_fee_cents=mandatory_fee_cents,
        optional_addons_cents=optional_addons_cents,
    )


def quote_financials_to_payload(financials: QuoteFinancials) -> dict[str, float]:
    return {
        "quoted_otd": cents_to_float(financials.quoted_otd_cents),
        "clean_otd": cents_to_float(financials.clean_otd_cents),
        "suspicious_fees_total": cents_to_float(financials.suspicious_fees_cents),
        "mandatory_fees_total": cents_to_float(financials.mandatory_fee_cents),
        "optional_addons_total": cents_to_float(financials.optional_addons_cents),
    }


def quote_financials_from_models(quote: Quote, fees: Iterable[FeeLine]) -> QuoteFinancials:
    return compute_clean_otd(quoted_otd=quote.out_the_door_total, fees=fees)
