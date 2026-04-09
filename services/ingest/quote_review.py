from __future__ import annotations

import re

from packages.db.models import VehicleRequest
from packages.schemas.core import QuoteParseResult


FINANCE_CONDITION_PATTERN = re.compile(
    r"\b(financing|finance|lease|monthly payment|apr|term|with approved credit|dealer financing)\b",
    re.IGNORECASE,
)


def message_needs_clarification(parsed: QuoteParseResult | None) -> bool:
    if parsed is None:
        return False
    return parsed.is_ambiguous or parsed.parse_confidence < 0.75


def request_vehicle_label(vehicle_request: VehicleRequest | None) -> str:
    if vehicle_request is None:
        return "dealer quote"
    return " ".join(
        part
        for part in [
            vehicle_request.year_range,
            vehicle_request.make,
            vehicle_request.model,
            vehicle_request.trim,
        ]
        if part
    )


def determine_missing_quote_items(parsed: QuoteParseResult | None, raw_text: str) -> list[str]:
    missing: list[str] = []
    lowered = raw_text.lower()
    if parsed is None or parsed.vehicle_price is None:
        missing.append("selling price")
    if parsed is None or parsed.out_the_door_total <= 0:
        missing.append("total out-the-door")

    fee_types = (
        {fee.type.value if hasattr(fee.type, "value") else str(fee.type) for fee in parsed.fees}
        if parsed
        else set()
    )
    if "doc" not in fee_types:
        missing.append("doc fee")
    if "tax" not in fee_types or "registration" not in fee_types:
        missing.append("tax and registration")
    if "vin" not in lowered and "stock" not in lowered:
        missing.append("VIN or stock number")
    return missing[:4] or ["fees and conditions"]


def quote_mentions_finance_conditions(raw_text: str) -> bool:
    return bool(FINANCE_CONDITION_PATTERN.search(raw_text or ""))
