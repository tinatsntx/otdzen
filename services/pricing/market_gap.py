from __future__ import annotations

import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import InventorySnapshot, MarketComparableSet
from services.inventory.sourcing import (
    market_gap_max_freshness_hours,
    market_gap_min_comparables,
    market_gap_min_dealers,
    median_or_none,
)


from decimal import Decimal


def calculate_market_gap(target_price: Decimal, average_price: Decimal) -> Decimal:
    if average_price <= 0:
        return Decimal("0")
    return (target_price - average_price) / average_price


async def compute_market_comparable_set(
    db: AsyncSession,
    *,
    target_snapshot: InventorySnapshot,
    radius_miles: int,
    explicit_comparables: list[dict[str, Any]] | None = None,
) -> tuple[MarketComparableSet, str]:
    comparables = explicit_comparables or await _load_snapshot_comparables(
        db, target_snapshot=target_snapshot
    )
    normalized = [_normalize_comparable(comparable) for comparable in comparables]
    normalized = [comparable for comparable in normalized if comparable is not None]

    exclusion_reasons: list[str] = []
    eligible = []
    for comparable in normalized:
        reasons = _comparable_exclusion_reasons(target_snapshot, comparable)
        if reasons:
            exclusion_reasons.extend(reasons)
            continue
        eligible.append(comparable)

    advertised_prices = [
        comparable["advertised_price"]
        for comparable in eligible
        if comparable.get("advertised_price") is not None
    ]
    msrps = [
        comparable["msrp"]
        for comparable in eligible
        if comparable.get("msrp") is not None
    ]
    discounts = [
        comparable["msrp"] - comparable["advertised_price"]
        for comparable in eligible
        if comparable.get("msrp") is not None
        and comparable.get("advertised_price") is not None
    ]
    dealer_ids = {
        str(
            comparable.get("dealer_id")
            or comparable.get("dealer_name")
            or comparable.get("source_url")
            or index
        )
        for index, comparable in enumerate(eligible)
    }

    median_advertised_price = median_or_none(advertised_prices)
    median_msrp = median_or_none(msrps)
    median_discount = median_or_none(discounts)
    target_discount = (
        float(target_snapshot.msrp) - float(target_snapshot.advertised_price)
        if target_snapshot.msrp is not None
        and target_snapshot.advertised_price is not None
        else None
    )
    confidence = market_gap_confidence(
        comparable_count=len(eligible),
        dealer_count=len(dealer_ids),
        max_freshness_hours=max(
            [float(item.get("freshness_hours") or 0) for item in eligible],
            default=9999.0,
        ),
        trim_complete=bool(
            target_snapshot.year
            and target_snapshot.make
            and target_snapshot.model
            and target_snapshot.trim
        ),
        prices_complete=bool(
            median_advertised_price is not None
            and target_snapshot.advertised_price is not None
        ),
    )
    comparable_set = MarketComparableSet(
        vehicle_request_id=target_snapshot.vehicle_request_id,
        target_inventory_snapshot_id=target_snapshot.id,
        source_id=target_snapshot.source_id,
        computed_at=utc_now(),
        radius_miles=radius_miles,
        comparable_count=len(eligible),
        dealer_count=len(dealer_ids),
        median_advertised_price=median_advertised_price,
        median_msrp=median_msrp,
        median_discount_from_msrp=median_discount,
        target_price_gap=(
            float(target_snapshot.advertised_price) - median_advertised_price
            if target_snapshot.advertised_price is not None
            and median_advertised_price is not None
            else None
        ),
        target_discount_gap=(
            target_discount - median_discount
            if target_discount is not None and median_discount is not None
            else None
        ),
        normalized_gap_basis="discount_from_msrp"
        if target_snapshot.msrp and median_msrp
        else "advertised_price",
        confidence_score=confidence,
        exclusion_reasons_json=sorted(set(exclusion_reasons)),
        raw_comparables_json=eligible,
    )
    db.add(comparable_set)
    await db.flush()
    return comparable_set, allowed_claim_level_for_set(comparable_set)


def market_gap_confidence(
    *,
    comparable_count: int,
    dealer_count: int,
    max_freshness_hours: float,
    trim_complete: bool,
    prices_complete: bool,
) -> float:
    if (
        comparable_count < market_gap_min_comparables()
        or dealer_count < market_gap_min_dealers()
    ):
        return 0.0
    if max_freshness_hours > market_gap_max_freshness_hours():
        return 0.0
    if not prices_complete:
        return 0.0
    score = 0.72
    score += min((comparable_count - market_gap_min_comparables()) * 0.02, 0.08)
    score += min((dealer_count - market_gap_min_dealers()) * 0.025, 0.075)
    if trim_complete:
        score += 0.07
    if max_freshness_hours <= 24:
        score += 0.03
    return round(min(score, 0.95), 3)


def allowed_claim_level_for_set(comparable_set: MarketComparableSet) -> str:
    if (
        comparable_set.comparable_count >= market_gap_min_comparables()
        and comparable_set.dealer_count >= market_gap_min_dealers()
        and comparable_set.confidence_score >= 0.80
    ):
        return "market_gap"
    return "none"


async def _load_snapshot_comparables(
    db: AsyncSession,
    *,
    target_snapshot: InventorySnapshot,
) -> list[dict[str, Any]]:
    result = await db.execute(
        select(InventorySnapshot)
        .where(
            InventorySnapshot.vehicle_request_id == target_snapshot.vehicle_request_id,
            InventorySnapshot.id != target_snapshot.id,
            InventorySnapshot.condition == "new",
            InventorySnapshot.vin.is_not(None),
            InventorySnapshot.advertised_price.is_not(None),
        )
        .order_by(
            InventorySnapshot.inventory_confidence_score.desc(),
            InventorySnapshot.freshness_hours.asc(),
        )
    )
    return [_snapshot_to_comparable(snapshot) for snapshot in result.scalars().all()]


def _snapshot_to_comparable(snapshot: InventorySnapshot) -> dict[str, Any]:
    return {
        "inventory_snapshot_id": snapshot.id,
        "dealer_id": snapshot.dealer_id,
        "source_url": snapshot.source_url,
        "year": snapshot.year,
        "make": snapshot.make,
        "model": snapshot.model,
        "trim": snapshot.trim,
        "drivetrain": snapshot.drivetrain,
        "condition": snapshot.condition,
        "vin": snapshot.vin,
        "availability_status": snapshot.availability_status,
        "advertised_price": snapshot.advertised_price,
        "msrp": snapshot.msrp,
        "freshness_hours": snapshot.freshness_hours,
    }


def _normalize_comparable(comparable: dict[str, Any]) -> dict[str, Any] | None:
    advertised_price = _float_or_none(comparable.get("advertised_price"))
    vin = str(comparable.get("vin") or "").strip().upper()
    if advertised_price is None or not vin:
        return None
    return {
        **comparable,
        "year": _int_or_none(comparable.get("year")),
        "make": _normalize_text(comparable.get("make")),
        "model": _normalize_text(comparable.get("model")),
        "trim": _normalize_text(comparable.get("trim")),
        "condition": _normalize_text(comparable.get("condition")) or "new",
        "vin": vin,
        "advertised_price": advertised_price,
        "msrp": _float_or_none(comparable.get("msrp")),
        "freshness_hours": _float_or_none(comparable.get("freshness_hours")) or 0,
    }


def _comparable_exclusion_reasons(
    target_snapshot: InventorySnapshot, comparable: dict[str, Any]
) -> list[str]:
    reasons: list[str] = []
    if comparable.get("condition") != "new":
        reasons.append("non_new_comparable")
    if comparable.get("freshness_hours", math.inf) > market_gap_max_freshness_hours():
        reasons.append("stale_comparable")
    for field in ("year", "make", "model", "trim"):
        target_value = _normalize_text(getattr(target_snapshot, field, None))
        comparable_value = _normalize_text(comparable.get(field))
        if target_value and comparable_value and target_value != comparable_value:
            reasons.append(f"{field}_mismatch")
    availability = _normalize_text(comparable.get("availability_status"))
    if availability in {"allocated", "sold_order", "sold", "unavailable"}:
        reasons.append("excluded_availability")
    return reasons


def _normalize_text(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
