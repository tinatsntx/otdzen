from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import (
    ActorType,
    ConversationChannel,
    ConversationState,
    MessageDirection,
    RequestStatus,
)
from packages.core.us_states import approximate_state_distance_miles, normalize_us_state_code
from packages.db.models import AuditEvent, Buyer, Conversation, Dealer, InventoryUnit, Message, Quote, VehicleRequest
from services.orchestrator.inventory import (
    dealer_inventory_research_service,
    inventory_sort_key,
)

logger = logging.getLogger("otdzen.sourcing")


@dataclass(frozen=True)
class DealerCoverageSummary:
    preferred_state: str | None
    matching_dealer_count: int
    in_state_dealer_count: int
    within_radius_count: int


@dataclass(frozen=True)
class DealerCoverageEntry:
    dealer: Dealer
    within_search_area: bool
    approximate_distance_miles: float | None
    inventory_units: list[InventoryUnit]


@dataclass(frozen=True)
class DealerCoverageSnapshot:
    summary: DealerCoverageSummary
    search_expanded: bool
    entries: list[DealerCoverageEntry]


async def resolve_request_purchase_state(request: VehicleRequest, db: AsyncSession) -> str | None:
    explicit_state = normalize_us_state_code(getattr(request, "purchase_state", None))
    if explicit_state:
        return explicit_state

    buyer_id = getattr(request, "buyer_id", None)
    if buyer_id is None:
        return None

    buyer = await db.get(Buyer, buyer_id)
    return normalize_us_state_code(buyer.home_state if buyer is not None else None)


def dealer_distance_miles(request: VehicleRequest, preferred_state: str | None, dealer: Dealer) -> float | None:
    if preferred_state is None:
        return None
    dealer_state = normalize_us_state_code(dealer.state)
    if dealer_state is None:
        return None
    if dealer_state == preferred_state:
        return 0.0
    return approximate_state_distance_miles(preferred_state, dealer_state)


def dealer_within_search_area(request: VehicleRequest, preferred_state: str | None, dealer: Dealer) -> bool:
    if preferred_state is None:
        return True

    dealer_state = normalize_us_state_code(dealer.state)
    if dealer_state is None:
        return False
    if dealer_state == preferred_state:
        return True

    distance = dealer_distance_miles(request, preferred_state, dealer)
    if distance is None:
        return False
    radius = max(int(getattr(request, "radius_miles", 0) or 0), 0)
    return radius > 0 and distance <= radius


async def _load_matching_dealers(request: VehicleRequest, db: AsyncSession) -> list[Dealer]:
    dealer_query = (
        select(Dealer)
        .where(
            func.lower(Dealer.franchise_brand) == request.make.strip().lower(),
            Dealer.active.is_(True),
            Dealer.contact_email.is_not(None),
        )
        .order_by(Dealer.response_score.desc(), Dealer.id.asc())
    )
    dealer_result = await db.execute(dealer_query)
    return dealer_result.scalars().all()


async def summarize_request_dealer_coverage(request: VehicleRequest, db: AsyncSession) -> DealerCoverageSummary:
    preferred_state = await resolve_request_purchase_state(request, db)
    dealers = await _load_matching_dealers(request, db)
    in_state_dealer_count = 0
    within_radius_count = 0
    for dealer in dealers:
        normalized_state = normalize_us_state_code(dealer.state)
        if preferred_state and normalized_state == preferred_state:
            in_state_dealer_count += 1
        if dealer_within_search_area(request, preferred_state, dealer):
            within_radius_count += 1

    return DealerCoverageSummary(
        preferred_state=preferred_state,
        matching_dealer_count=len(dealers),
        in_state_dealer_count=in_state_dealer_count,
        within_radius_count=within_radius_count,
    )


async def build_request_dealer_coverage(
    request: VehicleRequest,
    db: AsyncSession,
    *,
    refresh_inventory: bool,
) -> DealerCoverageSnapshot:
    summary = await summarize_request_dealer_coverage(request, db)
    dealers = await _load_matching_dealers(request, db)
    if not dealers:
        return DealerCoverageSnapshot(summary=summary, search_expanded=False, entries=[])

    local_dealers = [
        dealer for dealer in dealers if dealer_within_search_area(request, summary.preferred_state, dealer)
    ]
    search_pool = local_dealers or dealers
    search_expanded = bool(summary.preferred_state and not local_dealers and dealers)

    inventory_by_dealer = (
        await dealer_inventory_research_service.sync_inventory_for_request(request, search_pool, db)
        if refresh_inventory
        else await dealer_inventory_research_service.load_cached_matches(
            request,
            search_pool,
            db,
            fresh_only=False,
        )
    )

    def rank_key(dealer: Dealer) -> tuple[int, int, float, float, float, int]:
        distance = dealer_distance_miles(request, summary.preferred_state, dealer)
        units = inventory_by_dealer.get(dealer.id, [])
        best_unit = units[0] if units else None
        best_price = (
            best_unit.advertised_price
            if best_unit is not None and best_unit.advertised_price is not None
            else (best_unit.msrp if best_unit is not None and best_unit.msrp is not None else float("inf"))
        )
        return (
            0 if dealer_within_search_area(request, summary.preferred_state, dealer) else 1,
            0 if units else 1,
            best_price,
            distance if distance is not None else float("inf"),
            -float(dealer.response_score or 0.0),
            dealer.id,
        )

    ranked_entries = [
        DealerCoverageEntry(
            dealer=dealer,
            within_search_area=dealer_within_search_area(request, summary.preferred_state, dealer),
            approximate_distance_miles=dealer_distance_miles(request, summary.preferred_state, dealer),
            inventory_units=sorted(inventory_by_dealer.get(dealer.id, []), key=inventory_sort_key),
        )
        for dealer in sorted(search_pool, key=rank_key)
    ]

    return DealerCoverageSnapshot(
        summary=summary,
        search_expanded=search_expanded,
        entries=ranked_entries,
    )


async def _record_request_system_event(
    db: AsyncSession,
    *,
    request_id: int,
    event_type: str,
    payload: dict,
) -> None:
    db.add(
        AuditEvent(
            actor_type=ActorType.SYSTEM,
            actor_id="sourcing",
            event_type=event_type,
            entity_type="vehicle_request",
            entity_id=str(request_id),
            payload_json=payload,
        )
    )
    await db.flush()


def _message_subject(request: VehicleRequest, inventory_unit: InventoryUnit | None) -> str:
    if inventory_unit is not None and inventory_unit.vin:
        return f"Inquiry: {request.year_range} {request.make} {request.model} VIN {inventory_unit.vin}"
    return f"Inquiry: {request.year_range} {request.make} {request.model}"


def _message_body(request: VehicleRequest, inventory_unit: InventoryUnit | None) -> str:
    finance_text = "I am paying cash" if request.finance_mode.value == "cash" else f"I plan to {request.finance_mode.value}"
    inventory_context = f"I am looking to purchase a new {request.year_range} {request.make} {request.model} {request.trim} this week."

    if inventory_unit is not None:
        inventory_bits = []
        if inventory_unit.vin:
            inventory_bits.append(f"VIN {inventory_unit.vin}")
        if inventory_unit.stock_number:
            inventory_bits.append(f"stock {inventory_unit.stock_number}")
        inventory_label = " / ".join(inventory_bits)
        inventory_context = (
            f"I am looking to purchase your in-stock {request.year_range} {request.make} {request.model} {request.trim}"
            f"{f' ({inventory_label})' if inventory_label else ''} this week."
        )
        if inventory_unit.listing_url:
            inventory_context += f"\nI found the unit on your site here: {inventory_unit.listing_url}"

    return f"""Hi Internet Sales Team,

{inventory_context}
{finance_text}.
My target is a clean out-the-door number with taxes and mandatory fees included.

Could you please provide your best out-the-door price for this in-stock unit?
Please break out any dealer add-ons or mandatory accessories in your quote.
If there are optional protection packages or financing-only discounts, please identify them clearly.

Thanks,
OTDZEN AI Buyer Agent (on behalf of client)
"""


async def source_dealers_for_request(request: VehicleRequest, db: AsyncSession):
    """
    Finds active dealer contacts for the requested brand and bootstraps real outreach drafts.
    """
    if request.status not in {RequestStatus.SOURCING, RequestStatus.NO_DEALER_COVERAGE}:
        logger.warning("Request %s is not in SOURCING state. Skipping.", request.id)
        return 0

    coverage_snapshot = await build_request_dealer_coverage(request, db, refresh_inventory=True)
    coverage = coverage_snapshot.summary
    ranked_entries = coverage_snapshot.entries

    logger.info(
        "Sourcing dealers for Request %s (%s %s %s) in %s",
        request.id,
        request.year_range,
        request.make,
        request.model,
        coverage.preferred_state or "national roster",
    )

    if coverage.matching_dealer_count == 0:
        logger.info("No active dealer contacts found for %s on request %s", request.make, request.id)
        request.status = RequestStatus.NO_DEALER_COVERAGE
        await _record_request_system_event(
            db,
            request_id=request.id,
            event_type="dealer_sourcing.no_coverage",
            payload={
                "make": request.make,
                "purchase_state": coverage.preferred_state,
                "radius_miles": request.radius_miles,
            },
        )
        await db.flush()
        return 0

    await _record_request_system_event(
        db,
        request_id=request.id,
        event_type="dealer_sourcing.coverage_evaluated",
        payload={
            "purchase_state": coverage.preferred_state,
            "radius_miles": request.radius_miles,
            "matching_dealers": coverage.matching_dealer_count,
            "in_search_area_dealers": coverage.within_radius_count,
            "search_expanded": coverage_snapshot.search_expanded,
            "exact_inventory_dealers": sum(1 for entry in ranked_entries if entry.inventory_units),
        },
    )

    existing_result = await db.execute(
        select(Conversation.dealer_id).where(Conversation.vehicle_request_id == request.id)
    )
    existing_dealer_ids = set(existing_result.scalars().all())
    bootstrapped = 0

    for entry in ranked_entries[:8]:
        dealer = entry.dealer
        if dealer.id in existing_dealer_ids:
            continue

        lead_unit = entry.inventory_units[0] if entry.inventory_units else None
        conv = Conversation(
            buyer_id=request.buyer_id,
            dealer_id=dealer.id,
            vehicle_request_id=request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line=f"{request.year_range} {request.make} {request.model} {request.trim} OTD request",
            thread_token=f"request-{request.id}-dealer-{dealer.id}",
            dealer_email=dealer.contact_email,
            last_message_at=datetime.utcnow(),
        )
        db.add(conv)
        await db.flush()

        msg = Message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject=_message_subject(request, lead_unit),
            body_text=_message_body(request, lead_unit),
            to_address=dealer.contact_email,
        )
        db.add(msg)
        bootstrapped += 1

        await _record_request_system_event(
            db,
            request_id=request.id,
            event_type="dealer_sourcing.dealer_bootstrapped",
            payload={
                "dealer_id": dealer.id,
                "dealer_name": dealer.rooftop_name,
                "city": dealer.city,
                "state": dealer.state,
                "within_search_area": entry.within_search_area,
                "approximate_distance_miles": entry.approximate_distance_miles,
                "inventory_vin": lead_unit.vin if lead_unit is not None else None,
                "inventory_listing_url": lead_unit.listing_url if lead_unit is not None else None,
            },
        )

    if bootstrapped or existing_dealer_ids:
        request.status = RequestStatus.AWAITING_QUOTES

    await db.flush()
    logger.info("Successfully bootstrapped %s conversations for Request %s", bootstrapped, request.id)
    return bootstrapped
