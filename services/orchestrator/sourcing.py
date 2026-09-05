from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace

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
from packages.core.time import utc_now
from packages.core.us_states import approximate_state_distance_miles, normalize_us_state_code
from packages.db.models import (
    AuditEvent,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    DealerContactPoint,
    DealerEventTag,
    InventoryUnit,
    Message,
    VehicleRequest,
)
from services.billing.membership import get_buyer_membership_plan
from services.messaging.dealer_tags import dealer_tag_definition
from services.messaging.sms_bridge import allocate_masked_number_binding, normalize_sms_phone, sms_bridge_outbound_available
from services.messaging.webchat_discovery.controls import (
    contact_discovery_chat_first_enabled,
    contact_discovery_cooldown_until,
    contact_discovery_email_fallback_enabled,
    contact_discovery_min_attempts_before_email_fallback,
)
from services.messaging.webchat_discovery.models import (
    CONTACT_DISCOVERY_CHAT_ENGAGED,
    CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED,
    CONTACT_DISCOVERY_FAILURE_STATUSES,
    CONTACT_DISCOVERY_NO_AGENT_AVAILABLE,
    CONTACT_DISCOVERY_NO_WIDGET,
    CONTACT_DISCOVERY_REDIRECTED_TO_FORM,
    CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT,
    CONTACT_DISCOVERY_ERROR,
)
from services.messaging.templates import OUTBOUND_TEMPLATE_VERSION, render_initial_quote_request, render_sms_contact_request
from services.orchestrator.dealer_discovery import dealer_discovery_service
from services.orchestrator.inventory import (
    dealer_inventory_research_service,
    inventory_sort_key,
)

logger = logging.getLogger("otdzen.sourcing")
TRUSTED_EMAIL_CONTACT_DISCOVERY_SOURCES = {
    "chat_response",
    "page_scan",
    "voice_ai",
    "manual",
    "operator",
}
CHAT_FIRST_RETRY_STATUSES = {
    CONTACT_DISCOVERY_CHAT_ENGAGED,
    CONTACT_DISCOVERY_NO_WIDGET,
    CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT,
    CONTACT_DISCOVERY_NO_AGENT_AVAILABLE,
    CONTACT_DISCOVERY_REDIRECTED_TO_FORM,
    CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED,
    CONTACT_DISCOVERY_ERROR,
}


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


@dataclass(frozen=True)
class DealerOutreachDecision:
    channel: str | None
    contact_target: str | None
    contact_point: DealerContactPoint | None
    bootstrap_reason: str | None
    run_contact_discovery_now: bool
    queue_reason: str | None


@dataclass(frozen=True)
class DealerBootstrapContacts:
    email_contact_point: DealerContactPoint | None = None
    sms_contact_point: DealerContactPoint | None = None


@dataclass(frozen=True)
class PendingContactDiscoveryCandidate:
    buyer: Buyer
    vehicle_request: VehicleRequest
    dealer: Dealer
    entry_url: str
    queue_reason: str


def request_allows_incremental_sourcing(status: RequestStatus | str | None) -> bool:
    return status in {
        RequestStatus.SOURCING,
        RequestStatus.NO_DEALER_COVERAGE,
        RequestStatus.AWAITING_QUOTES,
    }


def _normalize_email(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    return normalized if "@" in normalized else ""


def _normalize_sms_target(value: str | None) -> str:
    return normalize_sms_phone(value) or ""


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


async def resolve_request_purchase_state(
    request: VehicleRequest,
    db: AsyncSession,
    *,
    buyer: Buyer | None = None,
    buyer_loaded: bool = False,
) -> str | None:
    explicit_state = normalize_us_state_code(getattr(request, "purchase_state", None))
    if explicit_state:
        return explicit_state

    buyer_id = getattr(request, "buyer_id", None)
    if buyer_id is None:
        return None

    if not buyer_loaded:
        buyer = await db.get(Buyer, buyer_id)
    return normalize_us_state_code(buyer.home_state if buyer is not None else None)


def resolve_request_search_city(request: VehicleRequest) -> str | None:
    return normalize_market_city(getattr(request, "search_city", None))


def default_contact_discovery_entry_url(dealer: Dealer) -> str | None:
    domain = (dealer.primary_domain or "").strip().lower().replace("www.", "")
    if not domain:
        return None
    if domain.startswith("http://") or domain.startswith("https://"):
        return domain
    return f"https://{domain}"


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
        )
        .order_by(Dealer.response_score.desc(), Dealer.id.asc())
    )
    dealer_result = await db.execute(dealer_query)
    dealers = [
        dealer for dealer in dealer_result.scalars().all() if brand_matches_make(dealer.franchise_brand, request.make)
    ]
    from packages.db.pilot_models import PilotEngagement
    pilot = (await db.execute(select(PilotEngagement).where(PilotEngagement.vehicle_request_id == request.id))).scalar_one_or_none()
    if pilot:
        from services.pilot.lifecycle import eligibility
        buyer = await db.get(Buyer, pilot.buyer_id)
        result = await eligibility(db, buyer, request, purchase_within_days=pilot.scope_snapshot["purchase_within_days"])
        allowed = {item["dealer_id"] for item in result["dealers"]}
        dealers = [dealer for dealer in dealers if dealer.id in allowed]
    return dealers


async def _request_membership_plan(db, buyer, request):
    from packages.db.pilot_models import PilotEngagement
    plan = get_buyer_membership_plan(buyer)
    pilot = (await db.execute(select(PilotEngagement).where(PilotEngagement.vehicle_request_id == request.id, PilotEngagement.buyer_id == buyer.id))).scalar_one_or_none()
    return replace(plan, max_dealer_outreach=pilot.contract_snapshot["maximum_dealers"]) if pilot else plan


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
    dealer_truth_penalties = await _load_dealer_truth_penalties(
        db,
        dealer_ids=[dealer.id for dealer in search_pool],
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
        adjusted_response_score = float(dealer.response_score or 0.0) - dealer_truth_penalties.get(dealer.id, 0.0)
        return (
            0 if dealer_within_search_area(request, summary.preferred_state, dealer) else 1,
            0 if normalize_us_state_code(dealer.state) == summary.preferred_state else 1,
            0 if units else 1,
            best_price,
            distance if distance is not None else float("inf"),
            -adjusted_response_score,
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


async def _load_dealer_truth_penalties(
    db: AsyncSession,
    *,
    dealer_ids: list[int],
) -> dict[int, float]:
    if not dealer_ids:
        return {}

    result = await db.execute(
        select(Conversation.dealer_id, DealerEventTag.tag, func.count(DealerEventTag.id))
        .join(Conversation, Conversation.id == DealerEventTag.conversation_id)
        .where(Conversation.dealer_id.in_(dealer_ids))
        .group_by(Conversation.dealer_id, DealerEventTag.tag)
    )
    category_weights = {
        "add_on_pressure": 0.08,
        "quote_quality": 0.06,
        "friction": 0.05,
        "routing": 0.04,
        "qualification": 0.04,
        "identity": 0.03,
    }
    penalties: dict[int, float] = {}
    for dealer_id, tag_id, raw_count in result.all():
        if dealer_id is None or not tag_id:
            continue
        definition = dealer_tag_definition(tag_id)
        weight = category_weights.get(definition.category if definition else "", 0.025)
        count = max(int(raw_count or 0), 1)
        penalties[int(dealer_id)] = min(
            penalties.get(int(dealer_id), 0.0) + (weight * min(count, 3)),
            0.25,
        )
    return penalties


async def _load_latest_contact_discovery_attempts(
    db: AsyncSession,
    *,
    vehicle_request_id: int,
    dealer_ids: list[int],
) -> dict[int, ContactDiscoveryAttempt]:
    if not dealer_ids:
        return {}

    result = await db.execute(
        select(ContactDiscoveryAttempt)
        .where(
            ContactDiscoveryAttempt.vehicle_request_id == vehicle_request_id,
            ContactDiscoveryAttempt.dealer_id.in_(dealer_ids),
        )
        .order_by(
            ContactDiscoveryAttempt.dealer_id.asc(),
            ContactDiscoveryAttempt.started_at.desc(),
            ContactDiscoveryAttempt.id.desc(),
        )
    )
    latest_by_dealer: dict[int, ContactDiscoveryAttempt] = {}
    for attempt in result.scalars().all():
        latest_by_dealer.setdefault(attempt.dealer_id, attempt)
    return latest_by_dealer


async def _load_contact_discovery_attempt_counts(
    db: AsyncSession,
    *,
    vehicle_request_id: int,
    dealer_ids: list[int],
) -> dict[int, int]:
    if not dealer_ids:
        return {}

    result = await db.execute(
        select(ContactDiscoveryAttempt.dealer_id, func.count(ContactDiscoveryAttempt.id))
        .where(
            ContactDiscoveryAttempt.vehicle_request_id == vehicle_request_id,
            ContactDiscoveryAttempt.dealer_id.in_(dealer_ids),
        )
        .group_by(ContactDiscoveryAttempt.dealer_id)
    )
    return {
        int(dealer_id): int(attempt_count or 0)
        for dealer_id, attempt_count in result.all()
        if dealer_id is not None
    }


async def _load_bootstrap_contact_points(
    db: AsyncSession,
    *,
    dealer_ids: list[int],
) -> dict[int, DealerBootstrapContacts]:
    if not dealer_ids:
        return {}

    result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id.in_(dealer_ids),
            DealerContactPoint.channel.in_(["email", "sms"]),
            DealerContactPoint.is_active.is_(True),
            DealerContactPoint.contact_value.is_not(None),
        )
        .order_by(
            DealerContactPoint.dealer_id.asc(),
            case(
                (DealerContactPoint.channel == "email", 0),
                (DealerContactPoint.channel == "sms", 1),
                else_=2,
            ),
            DealerContactPoint.last_verified_at.desc(),
            DealerContactPoint.score.desc(),
            DealerContactPoint.route_priority.asc(),
            DealerContactPoint.id.asc(),
        )
    )
    selected: dict[int, dict[str, DealerContactPoint | None]] = {}
    for point in result.scalars().all():
        if not (point.metadata_json or {}).get("bootstrap_eligible", True):
            continue
        bucket = selected.setdefault(point.dealer_id, {"email": None, "sms": None})
        if point.channel == "email" and bucket["email"] is None:
            bucket["email"] = point
        elif point.channel == "sms" and bucket["sms"] is None:
            bucket["sms"] = point
    return {
        dealer_id: DealerBootstrapContacts(
            email_contact_point=bucket.get("email"),
            sms_contact_point=bucket.get("sms"),
        )
        for dealer_id, bucket in selected.items()
    }


def decide_dealer_outreach(
    *,
    dealer: Dealer,
    latest_attempt: ContactDiscoveryAttempt | None,
    attempt_count: int,
    bootstrap_contacts: DealerBootstrapContacts | None,
    now: datetime,
) -> DealerOutreachDecision:
    direct_email = _normalize_email(dealer.contact_email)
    bootstrap_email_point = bootstrap_contacts.email_contact_point if bootstrap_contacts is not None else None
    bootstrap_sms_point = bootstrap_contacts.sms_contact_point if bootstrap_contacts is not None else None
    sms_target = (
        _normalize_sms_target(bootstrap_sms_point.contact_value if bootstrap_sms_point is not None else None)
        if sms_bridge_outbound_available()
        else ""
    )
    min_attempts_before_fallback = contact_discovery_min_attempts_before_email_fallback()

    def direct_email_fallback_allowed() -> bool:
        return bool(
            contact_discovery_email_fallback_enabled()
            and direct_email
            and attempt_count >= min_attempts_before_fallback
            and not sms_target
        )

    def bootstrap_email_point_is_trusted() -> bool:
        if bootstrap_email_point is None:
            return False
        if bootstrap_email_point.last_verified_at is not None:
            return True
        source = (bootstrap_email_point.discovery_source or "").strip().lower()
        return source in TRUSTED_EMAIL_CONTACT_DISCOVERY_SOURCES

    entry_url = default_contact_discovery_entry_url(dealer)

    if bootstrap_email_point is not None and (
        not contact_discovery_chat_first_enabled() or not entry_url or bootstrap_email_point_is_trusted()
    ):
        contact_email = _normalize_email(bootstrap_email_point.contact_value)
        if contact_email:
            return DealerOutreachDecision(
                channel=ConversationChannel.EMAIL.value,
                contact_target=contact_email,
                contact_point=bootstrap_email_point,
                bootstrap_reason="contact_discovery_contact_point",
                run_contact_discovery_now=False,
                queue_reason=None,
            )

    if contact_discovery_chat_first_enabled():
        if entry_url:
            latest_status = (latest_attempt.status or "").strip().lower() if latest_attempt is not None else ""
            if latest_attempt is None:
                return DealerOutreachDecision(
                    channel=None,
                    contact_target=None,
                    contact_point=None,
                    bootstrap_reason=None,
                    run_contact_discovery_now=True,
                    queue_reason="contact_discovery_initial",
                )
            if latest_status == "running":
                return DealerOutreachDecision(
                    channel=None,
                    contact_target=None,
                    contact_point=None,
                    bootstrap_reason=None,
                    run_contact_discovery_now=False,
                    queue_reason="contact_discovery_running",
                )
            if latest_attempt.contact_point_id is not None and sms_target:
                return DealerOutreachDecision(
                    channel=ConversationChannel.SMS.value,
                    contact_target=sms_target,
                    contact_point=bootstrap_sms_point,
                    bootstrap_reason="contact_discovery_sms_contact_point",
                    run_contact_discovery_now=False,
                    queue_reason=None,
                )
            if latest_attempt.contact_point_id is not None and bootstrap_email_point is None:
                cooldown_until = contact_discovery_cooldown_until(latest_attempt.status, latest_attempt.finished_at)
                if direct_email_fallback_allowed():
                    return DealerOutreachDecision(
                        channel=ConversationChannel.EMAIL.value,
                        contact_target=direct_email,
                        contact_point=None,
                        bootstrap_reason="fallback_direct_email_after_untrusted_contact",
                        run_contact_discovery_now=False,
                        queue_reason=None,
                    )
                return DealerOutreachDecision(
                    channel=None,
                    contact_target=None,
                    contact_point=None,
                    bootstrap_reason=None,
                    run_contact_discovery_now=cooldown_until is None or cooldown_until <= now,
                    queue_reason="contact_discovery_discovered_only",
                )
            if latest_status == CONTACT_DISCOVERY_CHAT_ENGAGED:
                cooldown_until = contact_discovery_cooldown_until(latest_attempt.status, latest_attempt.finished_at)
                return DealerOutreachDecision(
                    channel=None,
                    contact_target=None,
                    contact_point=None,
                    bootstrap_reason=None,
                    run_contact_discovery_now=cooldown_until is None or cooldown_until <= now,
                    queue_reason="contact_discovery_chat_engaged",
                )
            if latest_status in CONTACT_DISCOVERY_FAILURE_STATUSES:
                if sms_target:
                    return DealerOutreachDecision(
                        channel=ConversationChannel.SMS.value,
                        contact_target=sms_target,
                        contact_point=bootstrap_sms_point,
                        bootstrap_reason=f"fallback_sms_after_{latest_status}",
                        run_contact_discovery_now=False,
                        queue_reason=None,
                    )
                cooldown_until = contact_discovery_cooldown_until(latest_attempt.status, latest_attempt.finished_at)
                if direct_email_fallback_allowed():
                    return DealerOutreachDecision(
                        channel=ConversationChannel.EMAIL.value,
                        contact_target=direct_email,
                        contact_point=None,
                        bootstrap_reason=f"fallback_direct_email_after_{latest_status}",
                        run_contact_discovery_now=False,
                        queue_reason=None,
                    )
                if latest_status in CHAT_FIRST_RETRY_STATUSES:
                    return DealerOutreachDecision(
                        channel=None,
                        contact_target=None,
                        contact_point=None,
                        bootstrap_reason=None,
                        run_contact_discovery_now=cooldown_until is None or cooldown_until <= now,
                        queue_reason=f"contact_discovery_{latest_status or 'retry'}",
                    )
                return DealerOutreachDecision(
                    channel=None,
                    contact_target=None,
                    contact_point=None,
                    bootstrap_reason=None,
                    run_contact_discovery_now=cooldown_until is None or cooldown_until <= now,
                    queue_reason=f"contact_discovery_{latest_status or 'retry'}",
                )

    if sms_target:
        return DealerOutreachDecision(
            channel=ConversationChannel.SMS.value,
            contact_target=sms_target,
            contact_point=bootstrap_sms_point,
            bootstrap_reason="dealer_sms_contact_point",
            run_contact_discovery_now=False,
            queue_reason=None,
        )

    return DealerOutreachDecision(
        channel=ConversationChannel.EMAIL.value if direct_email else None,
        contact_target=direct_email or None,
        contact_point=None,
        bootstrap_reason="dealer_contact_email" if direct_email else None,
        run_contact_discovery_now=False,
        queue_reason=None,
    )


async def load_pending_contact_discovery_candidates(
    db: AsyncSession,
    *,
    max_candidates: int,
) -> list[PendingContactDiscoveryCandidate]:
    if max_candidates <= 0 or not contact_discovery_chat_first_enabled():
        return []

    request_result = await db.execute(
        select(VehicleRequest)
        .where(
            VehicleRequest.status.in_(
                [
                    RequestStatus.SOURCING,
                    RequestStatus.NO_DEALER_COVERAGE,
                    RequestStatus.AWAITING_QUOTES,
                ]
            )
        )
        .order_by(VehicleRequest.created_at.asc(), VehicleRequest.id.asc())
    )
    vehicle_requests = request_result.scalars().all()
    buyer_ids = {vehicle_request.buyer_id for vehicle_request in vehicle_requests if vehicle_request.buyer_id}
    buyers_by_id: dict[int, Buyer] = {}
    if buyer_ids:
        buyer_result = await db.execute(select(Buyer).where(Buyer.id.in_(buyer_ids)))
        buyers_by_id = {buyer.id: buyer for buyer in buyer_result.scalars().all()}

    candidates: list[PendingContactDiscoveryCandidate] = []
    for vehicle_request in vehicle_requests:
        if len(candidates) >= max_candidates:
            break

        buyer = buyers_by_id.get(vehicle_request.buyer_id) if vehicle_request.buyer_id else None
        if buyer is None:
            continue

        membership_plan = await _request_membership_plan(db, buyer, vehicle_request)
        coverage_snapshot = await build_request_dealer_coverage(vehicle_request, db, refresh_inventory=False)
        ranked_entries = coverage_snapshot.entries
        if not ranked_entries:
            continue

        conversation_result = await db.execute(
            select(Conversation.dealer_id).where(Conversation.vehicle_request_id == vehicle_request.id)
        )
        existing_dealer_ids = {
            dealer_id
            for dealer_id in conversation_result.scalars().all()
            if dealer_id is not None
        }
        available_slots = max(membership_plan.max_dealer_outreach - len(existing_dealer_ids), 0)
        if available_slots <= 0:
            continue

        dealer_ids = [entry.dealer.id for entry in ranked_entries]
        latest_attempts = await _load_latest_contact_discovery_attempts(
            db,
            vehicle_request_id=vehicle_request.id,
            dealer_ids=dealer_ids,
        )
        attempt_counts = await _load_contact_discovery_attempt_counts(
            db,
            vehicle_request_id=vehicle_request.id,
            dealer_ids=dealer_ids,
        )
        bootstrap_contact_points = await _load_bootstrap_contact_points(db, dealer_ids=dealer_ids)
        now = utc_now()

        for entry in ranked_entries:
            if len(candidates) >= max_candidates or available_slots <= 0:
                break
            dealer = entry.dealer
            latest_attempt = latest_attempts.get(dealer.id)
            decision = decide_dealer_outreach(
                dealer=dealer,
                latest_attempt=latest_attempt,
                attempt_count=attempt_counts.get(dealer.id, 0),
                bootstrap_contacts=bootstrap_contact_points.get(dealer.id),
                now=now,
            )
            if dealer.id in existing_dealer_ids and latest_attempt is None:
                continue
            if dealer.id in existing_dealer_ids and not decision.run_contact_discovery_now:
                continue
            if not decision.run_contact_discovery_now:
                continue
            entry_url = default_contact_discovery_entry_url(dealer)
            if not entry_url:
                continue
            candidates.append(
                PendingContactDiscoveryCandidate(
                    buyer=buyer,
                    vehicle_request=vehicle_request,
                    dealer=dealer,
                    entry_url=entry_url,
                    queue_reason=decision.queue_reason or "contact_discovery_initial",
                )
            )
            available_slots -= 1
    return candidates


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


def _desired_local_market_coverage_target(membership_plan) -> int:
    # Keep the local-market roster healthy without expanding discovery to the full plan cap.
    return min(max(int(membership_plan.max_dealer_outreach), 3), 5)


async def _supplement_request_dealer_roster(
    request: VehicleRequest,
    db: AsyncSession,
    *,
    membership_plan,
    coverage: DealerCoverageSummary,
) -> list[Dealer]:
    discovery_reason: str | None = None
    preferred_city = resolve_request_search_city(request)
    if coverage.matching_dealer_count == 0:
        discovery_reason = "no_matching_dealers"
    elif preferred_city is not None:
        desired_local_count = _desired_local_market_coverage_target(membership_plan)
        if coverage.within_radius_count < desired_local_count:
            discovery_reason = "local_coverage_gap"

    if discovery_reason is None:
        return []

    discovery_limit = max(membership_plan.max_dealer_outreach, 5)
    discovered_dealers = await dealer_discovery_service.discover_for_request(
        request,
        db,
        max_dealers=discovery_limit,
    )
    if not discovered_dealers:
        return []

    await _record_request_system_event(
        db,
        request_id=request.id,
        event_type="dealer_discovery.seeded",
        payload={
            "make": request.make,
            "purchase_state": coverage.preferred_state,
            "search_city": preferred_city,
            "radius_miles": request.radius_miles,
            "discovery_reason": discovery_reason,
            "within_radius_before": coverage.within_radius_count,
            "matching_before": coverage.matching_dealer_count,
            "discovered_count": len(discovered_dealers),
            "dealer_ids": [dealer.id for dealer in discovered_dealers],
        },
    )
    return discovered_dealers


async def bootstrap_sms_conversation_for_request_dealer(
    request: VehicleRequest,
    dealer: Dealer,
    db: AsyncSession,
    *,
    contact_point: DealerContactPoint | None = None,
    dealer_phone: str | None = None,
    inventory_unit: InventoryUnit | None = None,
) -> tuple[Conversation, Message, bool]:
    normalized_phone = _normalize_sms_target(
        dealer_phone or (contact_point.contact_value if contact_point is not None else None)
    )
    if not normalized_phone:
        raise ValueError("Dealer phone is required to bootstrap the SMS conversation")

    rendered_template = render_sms_contact_request(request, inventory_unit=inventory_unit)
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
            channel=ConversationChannel.SMS,
            state=ConversationState.DRAFTING,
            subject_line=rendered_template.subject,
            thread_token=f"request-{request.id}-dealer-{dealer.id}",
            external_thread_key=f"request-{request.id}-dealer-{dealer.id}",
            dealer_email=_normalize_email(dealer.contact_email) or None,
            last_message_at=utc_now(),
            disclosure_version=rendered_template.template_version,
            channel_strategy="sms_bridge",
        )
        db.add(existing_conversation)
        await db.flush()
    else:
        existing_conversation.subject_line = rendered_template.subject
        existing_conversation.state = ConversationState.DRAFTING
        existing_conversation.last_message_at = utc_now()
        existing_conversation.channel_strategy = "sms_bridge"

    binding, state = await allocate_masked_number_binding(
        db,
        conversation=existing_conversation,
        dealer=dealer,
        buyer_id=request.buyer_id,
        dealer_phone=normalized_phone,
    )
    existing_conversation.masked_number_binding_id = binding.id
    state.dealer_phone = normalized_phone
    state.state = "awaiting_dealer_opt_in"
    state.metadata_json = {
        **(state.metadata_json or {}),
        "handoff_goal": "capture_salesperson_email",
        "dealer_sms_consent_required": True,
        "dealer_sms_opt_in_keyword": "QUOTE",
    }

    existing_message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == existing_conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.SMS,
            Message.to_address == normalized_phone,
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    existing_message = existing_message_result.scalar_one_or_none()
    if existing_message is not None:
        if existing_message.sent_at is None:
            raw_payload = dict(existing_message.raw_payload or {}) if isinstance(existing_message.raw_payload, dict) else {}
            raw_payload.pop("sms_bridge_cold_outreach", None)
            raw_payload.update(
                {
                    "sms_bridge_requires_dealer_opt_in": True,
                    "sms_bridge_goal": "capture_salesperson_email",
                    "dealer_sms_opt_in_keyword": "QUOTE",
                }
            )
            existing_message.raw_payload = raw_payload
            if existing_message.delivery_status == "draft":
                existing_message.delivery_status = "opt_in_required"
            if existing_message.policy_status in (None, "pending", "allowed"):
                existing_message.policy_status = "opt_in_required"
        return existing_conversation, existing_message, False

    draft = Message(
        conversation_id=existing_conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.SMS,
        provider="twilio_sms",
        subject=rendered_template.subject,
        body_text=rendered_template.body_text,
        body_html=None,
        to_address=normalized_phone,
        from_address=binding.phone_number,
        external_to=normalized_phone,
        external_from=binding.phone_number,
        raw_payload={
            "render": rendered_template.render_metadata,
            "binding_id": binding.id,
            "masked_number": binding.phone_number,
            "dealer_phone": normalized_phone,
            "sms_bridge_requires_dealer_opt_in": True,
            "sms_bridge_goal": "capture_salesperson_email",
            "dealer_sms_opt_in_keyword": "QUOTE",
        },
        delivery_status="opt_in_required",
        parse_status="not_applicable",
        policy_status="opt_in_required",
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


async def source_dealers_for_request(request: VehicleRequest, db: AsyncSession):
    """
    Finds active dealer contacts for the requested brand and bootstraps real outreach drafts.
    """
    if not request_allows_incremental_sourcing(request.status):
        logger.warning("Request %s is not eligible for incremental sourcing. Skipping.", request.id)
        return 0

    buyer = await db.get(Buyer, request.buyer_id) if request.buyer_id else None
    membership_plan = await _request_membership_plan(db, buyer, request)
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

    discovered_dealers = await _supplement_request_dealer_roster(
        request,
        db,
        membership_plan=membership_plan,
        coverage=coverage,
    )
    if discovered_dealers:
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
    dealer_ids = [entry.dealer.id for entry in ranked_entries]
    latest_attempts = await _load_latest_contact_discovery_attempts(
        db,
        vehicle_request_id=request.id,
        dealer_ids=dealer_ids,
    )
    attempt_counts = await _load_contact_discovery_attempt_counts(
        db,
        vehicle_request_id=request.id,
        dealer_ids=dealer_ids,
    )
    bootstrap_contact_points = await _load_bootstrap_contact_points(db, dealer_ids=dealer_ids)
    now = utc_now()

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
    queued_discovery_dealers: list[dict[str, object | None]] = []

    for entry in ranked_entries:
        dealer = entry.dealer
        lead_unit = entry.inventory_units[0] if entry.inventory_units else None
        existing_conversations_for_dealer = existing_conversations_by_dealer.get(dealer.id, [])
        decision = decide_dealer_outreach(
            dealer=dealer,
            latest_attempt=latest_attempts.get(dealer.id),
            attempt_count=attempt_counts.get(dealer.id, 0),
            bootstrap_contacts=bootstrap_contact_points.get(dealer.id),
            now=now,
        )
        selected_channel = (decision.channel or "").strip().lower()
        selected_target = (
            _normalize_email(decision.contact_target)
            if selected_channel == ConversationChannel.EMAIL.value
            else _normalize_sms_target(decision.contact_target)
        )
        selected_contact_point = decision.contact_point
        if existing_conversations_for_dealer and selected_target:
            latest_existing_conversation = existing_conversations_for_dealer[-1]
            existing_target = (
                _normalize_email(latest_existing_conversation.dealer_email)
                if selected_channel == ConversationChannel.EMAIL.value
                else None
            )
            if (
                selected_channel == ConversationChannel.EMAIL.value
                and latest_existing_conversation.channel == ConversationChannel.EMAIL
                and existing_target == selected_target
            ):
                continue

        if not selected_target and decision.queue_reason:
            queued_discovery_dealers.append(
                {
                    "dealer_id": dealer.id,
                    "dealer_name": dealer.rooftop_name,
                    "queue_reason": decision.queue_reason,
                    "entry_url": default_contact_discovery_entry_url(dealer),
                    "within_search_area": entry.within_search_area,
                    "approximate_distance_miles": entry.approximate_distance_miles,
                }
            )

        if not existing_conversations_for_dealer and available_slots <= 0:
            break
        if not selected_target or not selected_channel:
            continue

        had_existing_conversation = bool(existing_conversations_for_dealer)
        effective_channel = selected_channel
        effective_target = selected_target
        effective_contact_point = selected_contact_point
        effective_bootstrap_reason = decision.bootstrap_reason
        if selected_channel == ConversationChannel.SMS.value:
            try:
                conv, msg, created_draft = await bootstrap_sms_conversation_for_request_dealer(
                    request,
                    dealer,
                    db,
                    contact_point=selected_contact_point,
                    dealer_phone=selected_target,
                    inventory_unit=lead_unit,
                )
            except RuntimeError as exc:
                await _record_request_system_event(
                    db,
                    request_id=request.id,
                    event_type="dealer_sourcing.sms_unavailable",
                    payload={
                        "dealer_id": dealer.id,
                        "dealer_name": dealer.rooftop_name,
                        "city": dealer.city,
                        "state": dealer.state,
                        "dealer_phone": selected_target,
                        "error": str(exc),
                    },
                )
                fallback_contact = (
                    bootstrap_contact_points.get(dealer.id).email_contact_point
                    if bootstrap_contact_points.get(dealer.id) is not None
                    else None
                )
                fallback_email = _normalize_email(
                    fallback_contact.contact_value if fallback_contact is not None else dealer.contact_email
                )
                if not contact_discovery_email_fallback_enabled() or not fallback_email:
                    continue
                effective_channel = ConversationChannel.EMAIL.value
                effective_target = fallback_email
                effective_contact_point = fallback_contact
                effective_bootstrap_reason = "sms_unavailable_fallback_email"
                conv, msg, created_draft = await bootstrap_email_conversation_for_request_dealer(
                    request,
                    dealer,
                    db,
                    contact_point=effective_contact_point,
                    dealer_email=effective_target,
                    inventory_unit=lead_unit,
                )
        else:
            conv, msg, created_draft = await bootstrap_email_conversation_for_request_dealer(
                request,
                dealer,
                db,
                contact_point=selected_contact_point,
                dealer_email=selected_target,
                inventory_unit=lead_unit,
            )

        if not created_draft:
            continue

        bootstrapped += 1
        if not had_existing_conversation:
            available_slots -= 1
            existing_conversations_by_dealer.setdefault(dealer.id, []).append(conv)
            existing_dealer_ids.add(dealer.id)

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
                "conversation_id": conv.id,
                "channel": effective_channel,
                "contact_target": effective_target,
                "inventory_vin": lead_unit.vin if lead_unit is not None else None,
                "inventory_listing_url": lead_unit.listing_url if lead_unit is not None else None,
                "bootstrap_reason": effective_bootstrap_reason,
                "contact_point_id": effective_contact_point.id if effective_contact_point is not None else None,
                "message_id": msg.id,
            },
        )

    if queued_discovery_dealers:
        await _record_request_system_event(
            db,
            request_id=request.id,
            event_type="dealer_sourcing.contact_discovery_queued",
            payload={
                "queued_count": len(queued_discovery_dealers),
                "dealers": queued_discovery_dealers,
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
    inventory_unit: InventoryUnit | None = None,
) -> tuple[Conversation, Message, bool]:
    normalized_email = _normalize_email(dealer_email or dealer.contact_email)
    if not normalized_email:
        raise ValueError("Dealer email is required to bootstrap the email conversation")

    rendered_template = render_initial_quote_request(request, inventory_unit=inventory_unit)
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
            last_message_at=utc_now(),
            disclosure_version=OUTBOUND_TEMPLATE_VERSION,
        )
        db.add(existing_conversation)
        await db.flush()
    else:
        existing_conversation.channel = ConversationChannel.EMAIL
        existing_conversation.dealer_email = normalized_email
        existing_conversation.subject_line = rendered_template.subject
        existing_conversation.state = ConversationState.DRAFTING
        existing_conversation.last_message_at = utc_now()
        existing_conversation.channel_strategy = None
        existing_conversation.masked_number_binding_id = None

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
