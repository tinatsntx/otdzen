from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from packages.db.models import Dealer, InventorySnapshot, InventorySource, MarketComparableSet, VehicleRequest
from services.inventory.sourcing import inventory_default_freshness_hours
from services.messaging.templates import disclosure_footer
from services.pricing.market_gap import allowed_claim_level_for_set


@dataclass(frozen=True)
class GeneratedInventoryHook:
    hook_type: str
    claim_level: str
    subject: str
    body_text: str
    evidence: dict[str, Any]


def generate_inventory_outreach_hook(
    *,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    snapshot: InventorySnapshot | None,
    source: InventorySource | None,
    market_comparable_set: MarketComparableSet | None = None,
    preferred_hook_type: str = "stock_specific",
) -> GeneratedInventoryHook:
    hook_type = _resolve_hook_type(
        snapshot=snapshot,
        market_comparable_set=market_comparable_set,
        preferred_hook_type=preferred_hook_type,
    )
    claim_level = _claim_level_for_hook(hook_type, snapshot=snapshot, market_comparable_set=market_comparable_set)
    if hook_type == "market_gap" and snapshot is not None and market_comparable_set is not None:
        subject, body = _market_gap_template(vehicle_request, dealer, snapshot, market_comparable_set)
    elif hook_type == "stock_specific" and snapshot is not None:
        subject, body = _stock_specific_template(vehicle_request, dealer, snapshot)
    elif hook_type == "availability_confirm" and snapshot is not None:
        subject, body = _availability_confirm_template(vehicle_request, dealer, snapshot)
    else:
        subject, body = _generic_itemized_otd_template(vehicle_request, dealer)
        hook_type = "generic_itemized_otd"
        claim_level = "none"

    body = f"{body.rstrip()}\n\n---\n{disclosure_footer()}"
    return GeneratedInventoryHook(
        hook_type=hook_type,
        claim_level=claim_level,
        subject=subject,
        body_text=body,
        evidence=_build_evidence(
            snapshot=snapshot,
            source=source,
            market_comparable_set=market_comparable_set,
            claim_level=claim_level,
        ),
    )


def _resolve_hook_type(
    *,
    snapshot: InventorySnapshot | None,
    market_comparable_set: MarketComparableSet | None,
    preferred_hook_type: str,
) -> str:
    preferred = (preferred_hook_type or "stock_specific").strip().lower()
    if snapshot is None:
        return "generic_itemized_otd"
    if (
        preferred == "market_gap"
        and market_comparable_set is not None
        and allowed_claim_level_for_set(market_comparable_set) == "market_gap"
        and float(snapshot.freshness_hours or 9999) <= inventory_default_freshness_hours()
    ):
        return "market_gap"
    if float(snapshot.freshness_hours or 9999) > inventory_default_freshness_hours():
        return "availability_confirm"
    if float(snapshot.inventory_confidence_score or 0) >= 0.80 and (snapshot.vin or snapshot.stock_number):
        return "stock_specific"
    if float(snapshot.inventory_confidence_score or 0) >= 0.60 and (snapshot.vin or snapshot.stock_number):
        return "availability_confirm"
    return "generic_itemized_otd"


def _claim_level_for_hook(
    hook_type: str,
    *,
    snapshot: InventorySnapshot | None,
    market_comparable_set: MarketComparableSet | None,
) -> str:
    if hook_type == "market_gap" and market_comparable_set is not None:
        return "market_gap"
    if snapshot is None or hook_type == "generic_itemized_otd":
        return "none"
    if hook_type == "stock_specific" and snapshot.advertised_price is not None:
        return "stock_vin_price"
    if snapshot.vin or snapshot.stock_number:
        return "stock_vin"
    return "none"


def _stock_specific_template(
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    snapshot: InventorySnapshot,
) -> tuple[str, str]:
    vehicle_label = _vehicle_label(vehicle_request, snapshot)
    subject = f"Stock #{snapshot.stock_number or 'available'} / {vehicle_label} - itemized OTD request"
    observed_price = (
        f"listed at {_money(snapshot.advertised_price)}"
        if snapshot.advertised_price is not None
        else "listed on your site"
    )
    body = f"""Hi {_dealer_name(dealer)} team,

OTDZEN Buying Desk is acting as an authorized automated purchase agent for a buyer looking for a new {vehicle_label} or a close match.

We found your {_stock_vin_phrase(snapshot)}, {observed_price} as of {_timestamp(snapshot.observed_at)}. Can you send a written itemized out-the-door quote today?

Please include:
- selling price before tax/title/license
- all mandatory dealer-installed products or add-ons
- doc fee and dealer fees
- taxes, title, registration, and government fees
- manufacturer incentives/rebates applied and any conditions
- whether the vehicle is available for purchase today

Thank you,
OTDZEN
Authorized automated purchase agent for the buyer"""
    return subject, body


def _market_gap_template(
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    snapshot: InventorySnapshot,
    comparable_set: MarketComparableSet,
) -> tuple[str, str]:
    vehicle_label = _vehicle_label(vehicle_request, snapshot)
    subject = f"Stock #{snapshot.stock_number or 'available'} pricing check - buyer ready for itemized OTD"
    market_reference = (
        f"{_money(comparable_set.median_advertised_price)} advertised"
        if comparable_set.median_advertised_price is not None
        else "the current comparable range"
    )
    body = f"""Hi {_dealer_name(dealer)} team,

OTDZEN Buying Desk is acting as an authorized automated purchase agent for a buyer looking for a new {vehicle_label}.

We found your {_stock_vin_phrase(snapshot)}, listed at {_money(snapshot.advertised_price)} as of {_timestamp(snapshot.observed_at)}. Based on our current comparable set within {comparable_set.radius_miles} miles, similar new units are advertised around {market_reference}, so we are checking whether your store can provide a clean itemized OTD that fits the buyer's target.

Can you send an itemized out-the-door quote today, including all mandatory add-ons, doc fee, taxes/title/registration, and incentive conditions?

Thank you,
OTDZEN
Authorized automated purchase agent for the buyer"""
    return subject, body


def _availability_confirm_template(
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    snapshot: InventorySnapshot,
) -> tuple[str, str]:
    vehicle_label = _vehicle_label(vehicle_request, snapshot)
    subject = f"Availability check: {vehicle_label} / Stock #{snapshot.stock_number or 'available'}"
    body = f"""Hi {_dealer_name(dealer)} team,

OTDZEN Buying Desk is acting as an authorized automated purchase agent for a buyer looking for a new {vehicle_label}.

We recently saw {_stock_vin_phrase(snapshot)} on your site. Can you confirm whether it is still available and send a written itemized out-the-door quote if it is?

Please include selling price, mandatory add-ons, doc fee, taxes/title/registration, government fees, and all incentive conditions.

Thank you,
OTDZEN
Authorized automated purchase agent for the buyer"""
    return subject, body


def _generic_itemized_otd_template(
    vehicle_request: VehicleRequest,
    dealer: Dealer,
) -> tuple[str, str]:
    vehicle_label = _vehicle_label(vehicle_request, None)
    subject = f"{vehicle_label} - itemized OTD request"
    body = f"""Hi {_dealer_name(dealer)} team,

OTDZEN Buying Desk is acting as an authorized automated purchase agent for a buyer looking for a new {vehicle_label} or a close match.

Can you send a written itemized out-the-door quote today for an available matching unit?

Please include selling price, VIN or stock number, mandatory add-ons, doc fee, taxes/title/registration, government fees, incentive conditions, and whether the unit is available for purchase today.

Thank you,
OTDZEN
Authorized automated purchase agent for the buyer"""
    return subject, body


def _build_evidence(
    *,
    snapshot: InventorySnapshot | None,
    source: InventorySource | None,
    market_comparable_set: MarketComparableSet | None,
    claim_level: str,
) -> dict[str, Any]:
    evidence: dict[str, Any] = {
        "claim_level": claim_level,
        "source": {
            "id": source.id if source is not None else None,
            "source_type": source.source_type if source is not None else None,
            "provider_name": source.provider_name if source is not None else None,
            "domain": source.domain if source is not None else None,
            "terms_review_status": source.terms_review_status if source is not None else None,
            "robots_status": source.robots_status if source is not None else None,
        },
    }
    if snapshot is not None:
        evidence["inventory_snapshot"] = {
            "id": snapshot.id,
            "source_url": snapshot.source_url,
            "observed_at": snapshot.observed_at.isoformat() if snapshot.observed_at else None,
            "freshness_hours": snapshot.freshness_hours,
            "inventory_confidence_score": snapshot.inventory_confidence_score,
            "vin": snapshot.vin,
            "stock_number": snapshot.stock_number,
            "advertised_price": snapshot.advertised_price,
            "msrp": snapshot.msrp,
            "conflict_flags": snapshot.conflict_flags_json or [],
        }
    if market_comparable_set is not None:
        evidence["market_comparable_set"] = {
            "id": market_comparable_set.id,
            "comparable_count": market_comparable_set.comparable_count,
            "dealer_count": market_comparable_set.dealer_count,
            "confidence_score": market_comparable_set.confidence_score,
            "median_advertised_price": market_comparable_set.median_advertised_price,
            "target_price_gap": market_comparable_set.target_price_gap,
        }
    return evidence


def _vehicle_label(vehicle_request: VehicleRequest, snapshot: InventorySnapshot | None) -> str:
    year = str(snapshot.year if snapshot is not None and snapshot.year else vehicle_request.year_range or "").strip()
    make = (snapshot.make if snapshot is not None and snapshot.make else vehicle_request.make or "").strip()
    model = (snapshot.model if snapshot is not None and snapshot.model else vehicle_request.model or "").strip()
    trim = (snapshot.trim if snapshot is not None and snapshot.trim else vehicle_request.trim or "").strip()
    return " ".join(part for part in [year, make, model, trim] if part)


def _stock_vin_phrase(snapshot: InventorySnapshot) -> str:
    parts = []
    if snapshot.stock_number:
        parts.append(f"Stock #{snapshot.stock_number}")
    if snapshot.vin:
        parts.append(f"VIN {snapshot.vin}")
    return ", ".join(parts) if parts else "this matching listing"


def _dealer_name(dealer: Dealer) -> str:
    return (dealer.rooftop_name or dealer.group_name or "Internet Sales").strip()


def _timestamp(value: datetime | None) -> str:
    if value is None:
        return "the latest inventory snapshot"
    return value.strftime("%Y-%m-%d %H:%M UTC")


def _money(value: float | None) -> str:
    if value is None:
        return "its listed price"
    return f"${float(value):,.0f}"
