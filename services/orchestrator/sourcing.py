from __future__ import annotations

import logging
import re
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
from packages.core.local_market import (
    approximate_city_distance_miles,
    cities_share_local_market,
    normalize_market_city,
)
from packages.core.us_states import approximate_state_distance_miles, normalize_us_state_code
from packages.db.models import (
    AuditEvent,
    Buyer,
    Conversation,
    Dealer,
    DealerContactPoint,
    InventoryUnit,
    Message,
    Quote,
    VehicleRequest,
)
from services.billing.membership import get_buyer_membership_plan
from services.messaging.templates import OUTBOUND_TEMPLATE_VERSION, render_initial_quote_request
from services.orchestrator.dealer_discovery import dealer_discovery_service
from services.orchestrator.inventory import (
    dealer_inventory_research_service,
    inventory_sort_key,
)

logger = logging.getLogger("otdzen.sourcing")


@dataclass(frozen=True)
class DealerCoverageSummary:
    preferred_state: str | None
    preferred_city: str | None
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


@dataclass(frozen=True)
class DealerReplayResult:
    request_ids: list[int]
    bootstrapped_conversations: int


def _normalize_email(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    return normalized if "@" in normalized else ""


def _brand_tokens(value: str | None) -> list[str]:
    normalized = re.sub(r"[^a-z0-9]+", " ", (value or "").strip().lower())
    return [token for token in normalized.split() if token]


def _contains_token_sequence(tokens: list[str], sequence: list[str]) -> bool:
    if not tokens or not sequence or len(sequence) > len(tokens):
        return False
    for start in range(len(tokens) - len(sequence) + 1):
        if tokens[start : start + len(sequence)] == sequence:
            return True
    return False


def brand_matches_make(dealer_brand: str | None, request_make: str | None) -> bool:
    dealer_tokens = _brand_tokens(dealer_brand)
    request_tokens = _brand_tokens(request_make)
    if not dealer_tokens or not request_tokens:
        return False
    return _contains_token_sequence(dealer_tokens, request_tokens) or _contains_token_sequence(
        request_tokens,
        dealer_tokens,
    )


async def resolve_request_purchase_state(request: VehicleRequest, db: AsyncSession) -> str | None:
    explicit_state = normalize_us_state_code(getattr(request, "purchase_state", None))
    if explicit_state:
        return explicit_state

    buyer_id = getattr(request, "buyer_id", None)
    if buyer_id is None:
        return None

    buyer = await db.get(Buyer, buyer_id)
    return normalize_us_state_code(buyer.home_state if buyer is not None else None)


def resolve_request_search_city(request: VehicleRequest) -> str | None:
    return normalize_market_city(getattr(request, "search_city", None))


def dealer_in_preferred_market(
    request: VehicleRequest,
    preferred_state: str | None,
    preferred_city: str | None,
    dealer: Dealer,
) -> bool:
    if preferred_state is None:
        return True

    dealer_state = normalize_us_state_code(dealer.state)
    if dealer_state != preferred_state:
        return False
    if preferred_city is None:
        return True
    return cities_share_local_market(preferred_state, preferred_city, dealer.city)


def dealer_distance_miles(request: VehicleRequest, preferred_state: str | None, dealer: Dealer) -> float | None:
    if preferred_state is None:
        return None
    dealer_state = normalize_us_state_code(dealer.state)
    if dealer_state is None:
        return None
    preferred_city = resolve_request_search_city(request)
    city_distance = approximate_city_distance_miles(preferred_state, preferred_city, dealer_state, dealer.city)
    if city_distance is not None:
        return city_distance
    if dealer_state == preferred_state and dealer_in_preferred_market(request, preferred_state, preferred_city, dealer):
        return 0.0
    if dealer_state == preferred_state:
        return None
    return approximate_state_distance_miles(preferred_state, dealer_state)


def dealer_within_search_area(request: VehicleRequest, preferred_state: str | None, dealer: Dealer) -> bool:
    if preferred_state is None:
        return True

    dealer_state = normalize_us_state_code(dealer.state)
    if dealer_state is None:
        return False
    preferred_city = resolve_request_search_city(request)
    if preferred_city is None:
        return dealer_state == preferred_state

    city_distance = approximate_city_distance_miles(preferred_state, preferred_city, dealer_state, dealer.city)
    if city_distance is not None:
        radius = max(int(getattr(request, "radius_miles", 0) or 0), 0)
        return radius > 0 and city_distance <= radius

    if dealer_state == preferred_state:
        return dealer_in_preferred_market(request, preferred_state, preferred_city, dealer)

    distance = dealer_distance_miles(request, preferred_state, dealer)
    if distance is None:
        return False
    radius = max(int(getattr(request, "radius_miles", 0) or 0), 0)
    return radius > 0 and distance <= radius


async def _load_matching_dealers(request: VehicleRequest, db: AsyncSession) -> list[Dealer]:
    dealer_query = (
        select(Dealer)
        .where(
            Dealer.active.is_(True),
            Dealer.contact_email.is_not(None),
        )
        .order_by(Dealer.response_score.desc(), Dealer.id.asc())
    )
    dealer_result = await db.execute(dealer_query)
    return [
        dealer for dealer in dealer_result.scalars().all() if brand_matches_make(dealer.franchise_brand, request.make)
    ]


async def summarize_request_dealer_coverage(request: VehicleRequest, db: AsyncSession) -> DealerCoverageSummary:
    preferred_state = await resolve_request_purchase_state(request, db)
    preferred_city = resolve_request_search_city(request)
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
        preferred_city=preferred_city,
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
            0 if normalize_us_state_code(dealer.state) == summary.preferred_state else 1,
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


async def source_dealers_for_request(request: VehicleRequest, db: AsyncSession):
    """
    Finds active dealer contacts for the requested brand and bootstraps real outreach drafts.
    """
    if request.status not in {RequestStatus.SOURCING, RequestStatus.NO_DEALER_COVERAGE}:
        logger.warning("Request %s is not in SOURCING state. Skipping.", request.id)
        return 0

    buyer = await db.get(Buyer, request.buyer_id) if request.buyer_id else None
    membership_plan = get_buyer_membership_plan(buyer)
    coverage_snapshot = await build_request_dealer_coverage(request, db, refresh_inventory=False)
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
        discovery_limit = max(membership_plan.max_dealer_outreach, 5)
        discovered_dealers = await dealer_discovery_service.discover_for_request(
            request,
            db,
            max_dealers=discovery_limit,
        )
        if discovered_dealers:
            await _record_request_system_event(
                db,
                request_id=request.id,
                event_type="dealer_discovery.seeded",
                payload={
                    "make": request.make,
                    "purchase_state": coverage.preferred_state,
                    "radius_miles": request.radius_miles,
                    "discovered_count": len(discovered_dealers),
                    "dealer_ids": [dealer.id for dealer in discovered_dealers],
                },
            )
            coverage_snapshot = await build_request_dealer_coverage(request, db, refresh_inventory=False)
            coverage = coverage_snapshot.summary
            ranked_entries = coverage_snapshot.entries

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
                "discovery_attempted": True,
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
        select(Conversation)
        .where(Conversation.vehicle_request_id == request.id)
        .order_by(Conversation.id.asc())
    )
    existing_conversations = existing_result.scalars().all()
    existing_conversations_by_dealer: dict[int, list[Conversation]] = {}
    for conversation in existing_conversations:
        existing_conversations_by_dealer.setdefault(conversation.dealer_id, []).append(conversation)
    existing_dealer_ids = set(existing_conversations_by_dealer.keys())
    available_slots = max(membership_plan.max_dealer_outreach - len(existing_dealer_ids), 0)

    if coverage.matching_dealer_count > membership_plan.max_dealer_outreach:
        await _record_request_system_event(
            db,
            request_id=request.id,
            event_type="dealer_sourcing.plan_capped",
            payload={
                "plan_tier": membership_plan.tier,
                "plan_label": membership_plan.label,
                "max_dealer_outreach": membership_plan.max_dealer_outreach,
                "matching_dealers": coverage.matching_dealer_count,
                "existing_threads": len(existing_dealer_ids),
            },
        )

    bootstrapped = 0

    for entry in ranked_entries:
        dealer = entry.dealer
        lead_unit = entry.inventory_units[0] if entry.inventory_units else None
        rendered_template = render_initial_quote_request(request, inventory_unit=lead_unit)
        existing_conversations_for_dealer = existing_conversations_by_dealer.get(dealer.id, [])
        if existing_conversations_for_dealer:
            normalized_dealer_email = _normalize_email(dealer.contact_email)
            if not normalized_dealer_email:
                continue
            if any(
                _normalize_email(conversation.dealer_email) == normalized_dealer_email
                for conversation in existing_conversations_for_dealer
            ):
                continue

            existing_conversation = existing_conversations_for_dealer[-1]
            pending_result = await db.execute(
                select(Message.id)
                .where(
                    Message.conversation_id == existing_conversation.id,
                    Message.direction == MessageDirection.OUTBOUND,
                    Message.sent_at.is_(None),
                    Message.delivery_status.in_(["draft", "send_failed"]),
                    func.lower(Message.to_address) == normalized_dealer_email,
                )
                .limit(1)
            )
            if pending_result.scalar_one_or_none() is not None:
                continue

            previous_email = existing_conversation.dealer_email
            existing_conversation.dealer_email = dealer.contact_email
            existing_conversation.subject_line = rendered_template.subject
            existing_conversation.state = ConversationState.DRAFTING
            existing_conversation.last_message_at = datetime.utcnow()
            db.add(
                Message(
                    conversation_id=existing_conversation.id,
                    direction=MessageDirection.OUTBOUND,
                    channel=ConversationChannel.EMAIL,
                    provider="sendgrid",
                    subject=rendered_template.subject,
                    body_text=rendered_template.body_text,
                    body_html=rendered_template.body_html,
                    to_address=dealer.contact_email,
                    raw_payload={"render": rendered_template.render_metadata},
                    delivery_status="draft",
                    parse_status="not_applicable",
                )
            )
            bootstrapped += 1
            await _record_request_system_event(
                db,
                request_id=request.id,
                event_type="dealer_sourcing.recipient_retargeted",
                payload={
                    "dealer_id": dealer.id,
                    "dealer_name": dealer.rooftop_name,
                    "conversation_id": existing_conversation.id,
                    "old_email": previous_email,
                    "new_email": dealer.contact_email,
                    "within_search_area": entry.within_search_area,
                    "approximate_distance_miles": entry.approximate_distance_miles,
                },
            )
            continue

        if available_slots <= 0:
            break

        conv = Conversation(
            buyer_id=request.buyer_id,
            dealer_id=dealer.id,
            vehicle_request_id=request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line=rendered_template.subject,
            thread_token=f"request-{request.id}-dealer-{dealer.id}",
            external_thread_key=f"request-{request.id}-dealer-{dealer.id}",
            dealer_email=dealer.contact_email,
            last_message_at=datetime.utcnow(),
            disclosure_version=OUTBOUND_TEMPLATE_VERSION,
        )
        db.add(conv)
        await db.flush()

        msg = Message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            provider="sendgrid",
            subject=rendered_template.subject,
            body_text=rendered_template.body_text,
            body_html=rendered_template.body_html,
            to_address=dealer.contact_email,
            raw_payload={"render": rendered_template.render_metadata},
            delivery_status="draft",
            parse_status="not_applicable",
        )
        db.add(msg)
        bootstrapped += 1
        available_slots -= 1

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


async def bootstrap_email_conversation_for_request_dealer(
    request: VehicleRequest,
    dealer: Dealer,
    db: AsyncSession,
    *,
    contact_point: DealerContactPoint | None = None,
    dealer_email: str | None = None,
) -> tuple[Conversation, Message, bool]:
    normalized_email = _normalize_email(dealer_email or dealer.contact_email)
    if not normalized_email:
        raise ValueError("Dealer email is required to bootstrap the email conversation")

    rendered_template = render_initial_quote_request(request)
    existing_result = await db.execute(
        select(Conversation)
        .where(
            Conversation.vehicle_request_id == request.id,
            Conversation.dealer_id == dealer.id,
        )
        .order_by(Conversation.id.asc())
    )
    existing_conversations = existing_result.scalars().all()
    existing_conversation = existing_conversations[-1] if existing_conversations else None

    if existing_conversation is None:
        existing_conversation = Conversation(
            buyer_id=request.buyer_id,
            dealer_id=dealer.id,
            vehicle_request_id=request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line=rendered_template.subject,
            thread_token=f"request-{request.id}-dealer-{dealer.id}",
            external_thread_key=f"request-{request.id}-dealer-{dealer.id}",
            dealer_email=normalized_email,
            last_message_at=datetime.utcnow(),
            disclosure_version=OUTBOUND_TEMPLATE_VERSION,
        )
        db.add(existing_conversation)
        await db.flush()
    else:
        existing_conversation.dealer_email = normalized_email
        existing_conversation.subject_line = rendered_template.subject
        existing_conversation.state = ConversationState.DRAFTING
        existing_conversation.last_message_at = datetime.utcnow()

    pending_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == existing_conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.EMAIL,
            Message.sent_at.is_(None),
            Message.delivery_status.in_(["draft", "send_failed"]),
            func.lower(Message.to_address) == normalized_email,
        )
        .order_by(Message.id.asc())
        .limit(1)
    )
    pending = pending_result.scalar_one_or_none()
    if pending is not None:
        return existing_conversation, pending, False

    draft = Message(
        conversation_id=existing_conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        provider="sendgrid",
        subject=rendered_template.subject,
        body_text=rendered_template.body_text,
        body_html=rendered_template.body_html,
        to_address=normalized_email,
        raw_payload={"render": rendered_template.render_metadata},
        delivery_status="draft",
        parse_status="not_applicable",
    )
    if contact_point is not None:
        draft.raw_payload = {
            **(draft.raw_payload or {}),
            "contact_point_id": contact_point.id,
            "contact_discovery_source": contact_point.discovery_source,
        }
    db.add(draft)
    await db.flush()
    return existing_conversation, draft, True


async def bootstrap_pending_requests_for_dealer(dealer: Dealer, db: AsyncSession) -> DealerReplayResult:
    normalized_email = (dealer.contact_email or "").strip().lower()
    if not dealer.active or not normalized_email:
        return DealerReplayResult(request_ids=[], bootstrapped_conversations=0)

    request_result = await db.execute(
        select(VehicleRequest)
        .where(
            VehicleRequest.status.in_([RequestStatus.SOURCING, RequestStatus.NO_DEALER_COVERAGE]),
        )
        .order_by(VehicleRequest.created_at.asc(), VehicleRequest.id.asc())
    )

    request_ids: list[int] = []
    total_bootstrapped = 0
    for vehicle_request in request_result.scalars().all():
        if not brand_matches_make(dealer.franchise_brand, vehicle_request.make):
            continue
        bootstrapped_count = await source_dealers_for_request(vehicle_request, db)
        if bootstrapped_count <= 0:
            continue
        request_ids.append(vehicle_request.id)
        total_bootstrapped += bootstrapped_count

    return DealerReplayResult(
        request_ids=request_ids,
        bootstrapped_conversations=total_bootstrapped,
    )
