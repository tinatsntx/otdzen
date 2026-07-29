from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import QuoteStatus
from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationRequest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotOutreachRun,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    DealerContactPoint,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    Quote,
    RouteStrategy,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from services.api.internal_records import is_internal_dealer_record
from services.orchestrator.autopilot_execution_readiness import READY_STATUS, build_autopilot_execution_readiness
from services.orchestrator.sourcing import (
    brand_matches_make,
    dealer_within_search_area,
    resolve_request_purchase_state,
)
from services.policy.launch_eligibility import (
    AUTOPILOT_DRAFT_REVIEW_CHANNEL,
    AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    evaluate_autopilot_launch_eligibility,
)


AUTOPILOT_TARGET_SET_STRATEGY_VERSION = "autopilot-dealer-target-set-v1"
TARGET_SET_SOURCE = "staged_run_snapshot"
TARGET_SET_READY = "ready"
TARGET_SET_BLOCKED = "blocked"
TARGET_SET_MISSING_CONTEXT = "missing_context"
TARGET_INCLUDED = "included"
TARGET_BLOCKED = "blocked"
TARGET_REVIEW_REQUIRED = "review_required"
TARGET_MISSING_CONTEXT = "missing_context"

TRACKED_FORBIDDEN_SIDE_EFFECT_MODELS: dict[str, Any] = {
    "conversations": Conversation,
    "messages": Message,
    "webforms": WebformAttempt,
    "sms_bridge_states": SmsBridgeState,
    "masked_number_bindings": MaskedNumberBinding,
    "voice_calls": VoiceCallAttempt,
    "contact_discovery": ContactDiscoveryAttempt,
    "webchat_transcripts": WebchatTranscript,
    "email_delivery_events": EmailDeliveryEvent,
}


class AutopilotTargetingError(ValueError):
    pass


@dataclass
class DealerCandidate:
    dealer_id: int
    source_labels: set[str] = field(default_factory=set)
    quote_ids: list[int] = field(default_factory=list)
    conversation_ids: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class ContactSnapshot:
    contact_available: bool
    contact_point_id: int | None
    route_priority: int | None
    trust_score: float | None
    summary: dict[str, Any]
    warnings: list[str]


async def autopilot_targeting_side_effect_counts(db: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, model in TRACKED_FORBIDDEN_SIDE_EFFECT_MODELS.items():
        counts[name] = int((await db.execute(select(func.count(model.id)))).scalar_one() or 0)
    return counts


def autopilot_targeting_side_effect_delta(before: dict[str, int], after: dict[str, int]) -> dict[str, Any]:
    delta = {name: int(after.get(name, 0)) - int(before.get(name, 0)) for name in sorted(set(before) | set(after))}
    return {
        "before": before,
        "after": after,
        "delta": delta,
        "all_zero": all(count == 0 for count in delta.values()),
    }


def autopilot_dealer_target_set_idempotency_key(run: AutopilotOutreachRun) -> str:
    snapshot_time = run.updated_at or run.created_at or run.staged_at
    snapshot_token = snapshot_time.isoformat() if snapshot_time is not None else "no-run-timestamp"
    return (
        f"autopilot-dealer-target-set:{run.id}:{run.status}:{run.activation_request_id}:"
        f"{run.preflight_report_id}:{snapshot_token}:{AUTOPILOT_TARGET_SET_STRATEGY_VERSION}"
    )


async def get_autopilot_dealer_target_set_by_key(
    db: AsyncSession,
    *,
    idempotency_key: str,
) -> AutopilotDealerTargetSet | None:
    result = await db.execute(
        select(AutopilotDealerTargetSet)
        .where(AutopilotDealerTargetSet.idempotency_key == idempotency_key)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def latest_autopilot_dealer_target_set_for_run(
    db: AsyncSession,
    *,
    outreach_run_id: int,
) -> AutopilotDealerTargetSet | None:
    result = await db.execute(
        select(AutopilotDealerTargetSet)
        .where(AutopilotDealerTargetSet.outreach_run_id == outreach_run_id)
        .order_by(AutopilotDealerTargetSet.created_at.desc(), AutopilotDealerTargetSet.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def load_autopilot_dealer_targets(
    db: AsyncSession,
    *,
    target_set_id: int,
) -> list[AutopilotDealerTarget]:
    result = await db.execute(
        select(AutopilotDealerTarget)
        .where(AutopilotDealerTarget.target_set_id == target_set_id)
        .order_by(AutopilotDealerTarget.recommended_order.asc(), AutopilotDealerTarget.id.asc())
    )
    return list(result.scalars().all())


async def _load_dealers_by_id(db: AsyncSession, dealer_ids: list[int]) -> dict[int, Dealer]:
    unique_ids = list(dict.fromkeys(dealer_id for dealer_id in dealer_ids if dealer_id))
    if not unique_ids:
        return {}
    result = await db.execute(select(Dealer).where(Dealer.id.in_(unique_ids)))
    return {dealer.id: dealer for dealer in result.scalars().all()}


def _upsert_candidate(candidates: dict[int, DealerCandidate], dealer_id: int, source_label: str) -> DealerCandidate:
    candidate = candidates.setdefault(dealer_id, DealerCandidate(dealer_id=dealer_id))
    candidate.source_labels.add(source_label)
    return candidate


async def _collect_dealer_candidates(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    buyer: Buyer | None,
) -> list[tuple[Dealer, DealerCandidate]]:
    candidates: dict[int, DealerCandidate] = {}
    purchase_state = await resolve_request_purchase_state(vehicle_request, db, buyer=buyer, buyer_loaded=buyer is not None)

    quote_result = await db.execute(
        select(Quote)
        .where(
            Quote.vehicle_request_id == vehicle_request.id,
            Quote.dealer_id.is_not(None),
            Quote.status != QuoteStatus.SUPERSEDED,
        )
        .order_by(Quote.id.asc())
    )
    for quote in quote_result.scalars().all():
        candidate = _upsert_candidate(candidates, int(quote.dealer_id), "request_quote")
        candidate.quote_ids.append(int(quote.id))

    conversation_result = await db.execute(
        select(Conversation)
        .where(
            Conversation.vehicle_request_id == vehicle_request.id,
            Conversation.dealer_id.is_not(None),
        )
        .order_by(Conversation.id.asc())
    )
    for conversation in conversation_result.scalars().all():
        candidate = _upsert_candidate(candidates, int(conversation.dealer_id), "request_conversation")
        candidate.conversation_ids.append(int(conversation.id))

    dealer_result = await db.execute(
        select(Dealer)
        .where(Dealer.active.is_(True))
        .order_by(Dealer.response_score.desc(), Dealer.id.asc())
    )
    for dealer in dealer_result.scalars().all():
        if (
            dealer.id is not None
            and brand_matches_make(dealer.franchise_brand, vehicle_request.make)
            and dealer_within_search_area(vehicle_request, purchase_state, dealer)
        ):
            _upsert_candidate(candidates, int(dealer.id), "brand_market_match")

    dealers_by_id = await _load_dealers_by_id(db, list(candidates))
    visible_candidates: list[tuple[Dealer, DealerCandidate]] = []
    for dealer_id, candidate in candidates.items():
        dealer = dealers_by_id.get(dealer_id)
        if dealer is None or not dealer.active or is_internal_dealer_record(dealer):
            continue
        if not dealer_within_search_area(vehicle_request, purchase_state, dealer):
            continue
        visible_candidates.append((dealer, candidate))

    return sorted(
        visible_candidates,
        key=lambda pair: (
            0 if pair[1].quote_ids else 1,
            -float(pair[0].response_score or 0.0),
            (pair[0].rooftop_name or "").lower(),
            int(pair[0].id or 0),
        ),
    )


async def _contact_snapshot_for_dealer(db: AsyncSession, dealer: Dealer) -> ContactSnapshot:
    route_result = await db.execute(
        select(RouteStrategy)
        .where(RouteStrategy.dealer_id == dealer.id)
        .order_by(RouteStrategy.score.desc(), RouteStrategy.id.desc())
        .limit(1)
    )
    route_strategy = route_result.scalar_one_or_none()
    contact_points_result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id == dealer.id,
            DealerContactPoint.is_active.is_(True),
        )
        .order_by(DealerContactPoint.route_priority.asc(), DealerContactPoint.score.desc(), DealerContactPoint.id.asc())
    )
    contact_points = list(contact_points_result.scalars().all())

    route_contact_point: DealerContactPoint | None = None
    if route_strategy and route_strategy.selected_contact_point_id:
        route_contact_point = next(
            (point for point in contact_points if point.id == route_strategy.selected_contact_point_id),
            None,
        )
    email_contact_point = next(
        (
            point
            for point in contact_points
            if point.channel == "email" and bool((point.contact_value or "").strip())
        ),
        None,
    )
    selected = route_contact_point if route_contact_point and route_contact_point.channel == "email" else email_contact_point
    dealer_email_present = bool((dealer.contact_email or "").strip())
    contact_available = selected is not None or dealer_email_present
    route_priority = selected.route_priority if selected is not None else 10 if dealer_email_present else None
    trust_values = [float(dealer.response_score or 0.0)]
    if selected is not None:
        trust_values.append(float(selected.score or 0.0))
    if route_strategy is not None:
        trust_values.append(float(route_strategy.score or 0.0))
    trust_score = round(max(trust_values), 4) if trust_values else None

    warnings: list[str] = []
    if not contact_available:
        warnings.append("No existing safe dealer email contact is available. Contact discovery was not started.")
    if route_strategy and route_strategy.channel != "email":
        warnings.append("Existing route evidence prefers a non-email channel; target set remains draft-review only.")

    return ContactSnapshot(
        contact_available=contact_available,
        contact_point_id=selected.id if selected is not None else None,
        route_priority=route_priority,
        trust_score=trust_score,
        summary={
            "source": "existing_contact_context",
            "dealer_record_email_present": dealer_email_present,
            "active_email_contact_point_present": email_contact_point is not None,
            "route_strategy_present": route_strategy is not None,
            "route_strategy_id": route_strategy.id if route_strategy is not None else None,
            "route_channel": route_strategy.channel if route_strategy is not None else None,
            "contact_point_id": selected.id if selected is not None else None,
            "contact_point_source": selected.discovery_source if selected is not None else ("dealer_record" if dealer_email_present else None),
            "route_priority": route_priority,
            "raw_contact_value_included": False,
            "contact_discovery_started": False,
        },
        warnings=warnings,
    )


def _target_set_status(targets: list[dict[str, Any]], *, side_effects_confirmed: bool) -> str:
    if not side_effects_confirmed:
        return TARGET_SET_BLOCKED
    if any(target["status"] == TARGET_INCLUDED for target in targets):
        return TARGET_SET_READY
    if targets and all(target["status"] == TARGET_MISSING_CONTEXT for target in targets):
        return TARGET_SET_MISSING_CONTEXT
    if not targets:
        return TARGET_SET_MISSING_CONTEXT
    return TARGET_SET_BLOCKED


async def build_autopilot_dealer_target_set(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
    buyer: Buyer | None,
    created_by_operator_id: int | None,
    require_execution_readiness: bool = True,
) -> tuple[AutopilotDealerTargetSet, bool]:
    if run.status != "staged":
        raise AutopilotTargetingError("Only staged outreach runs can build dealer target sets.")
    if run.expires_at is not None and run.expires_at <= utc_now():
        raise AutopilotTargetingError("Expired staged outreach runs cannot build dealer target sets.")
    if run.activation_request_id != activation.id or run.vehicle_request_id != vehicle_request.id:
        raise AutopilotTargetingError("Outreach run is not aligned with the activation and vehicle request.")

    if require_execution_readiness:
        readiness = await build_autopilot_execution_readiness(
            db,
            activation=activation,
            staged_run=run,
        )
        if (
            readiness.get("status") != READY_STATUS
            or readiness.get("ready") is not True
        ):
            raise AutopilotTargetingError(
                "Execution readiness must pass before building dealer target sets."
            )

    idempotency_key = autopilot_dealer_target_set_idempotency_key(run)
    existing = await get_autopilot_dealer_target_set_by_key(db, idempotency_key=idempotency_key)
    if existing is not None:
        return existing, False

    before_counts = await autopilot_targeting_side_effect_counts(db)
    candidates = await _collect_dealer_candidates(db, vehicle_request=vehicle_request, buyer=buyer)
    target_payloads: list[dict[str, Any]] = []
    purchase_state = await resolve_request_purchase_state(vehicle_request, db, buyer=buyer, buyer_loaded=buyer is not None)

    for recommended_order, (dealer, candidate) in enumerate(candidates, start=1):
        contact = await _contact_snapshot_for_dealer(db, dealer)
        launch = await evaluate_autopilot_launch_eligibility(
            db,
            state_code=purchase_state,
            channel=AUTOPILOT_DRAFT_REVIEW_CHANNEL,
            disclosure_version=AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
        )
        blocking_reasons: list[str] = []
        warnings = list(contact.warnings)
        if launch.status == "blocked":
            status = TARGET_BLOCKED
            blocking_reasons.append(launch.operator_message)
        elif not contact.contact_available:
            status = TARGET_MISSING_CONTEXT
            blocking_reasons.append("Existing dealer contact context is missing; no discovery was started.")
        elif launch.allowed is True:
            status = TARGET_INCLUDED
        else:
            status = TARGET_REVIEW_REQUIRED
            blocking_reasons.append(launch.operator_message)

        target_payloads.append(
            {
                "dealer": dealer,
                "candidate": candidate,
                "status": status,
                "channel": AUTOPILOT_DRAFT_REVIEW_CHANNEL,
                "recommended_order": recommended_order,
                "route_priority": contact.route_priority,
                "trust_score": contact.trust_score,
                "launch_eligibility_status": launch.status,
                "contact_point_id": contact.contact_point_id,
                "contact_evidence_summary_json": contact.summary,
                "blocking_reasons_json": blocking_reasons,
                "warnings_json": warnings,
                "metadata_json": {
                    "source_labels": sorted(candidate.source_labels),
                    "quote_ids": candidate.quote_ids,
                    "conversation_ids": candidate.conversation_ids,
                    "dealer_state": dealer.state,
                    "dealer_city": dealer.city,
                    "franchise_brand": dealer.franchise_brand,
                    "launch_eligibility": {
                        "status": launch.status,
                        "allowed": launch.allowed,
                        "channel": launch.channel,
                        "disclosure_version": launch.disclosure_version,
                        "matched_rule_id": launch.matched_rule_id,
                        "reason": launch.reason,
                    },
                    "outreach_triggered": False,
                },
            }
        )

    after_counts = await autopilot_targeting_side_effect_counts(db)
    side_effect_counts = autopilot_targeting_side_effect_delta(before_counts, after_counts)
    side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    status = _target_set_status(target_payloads, side_effects_confirmed=side_effects_confirmed)
    if not side_effects_confirmed:
        target_payloads = [
            {
                **payload,
                "status": TARGET_BLOCKED,
                "blocking_reasons_json": [
                    *list(payload["blocking_reasons_json"]),
                    "Building the target set changed outbound/channel side-effect counts.",
                ],
            }
            for payload in target_payloads
        ]

    target_set = AutopilotDealerTargetSet(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation_request_id=activation.id,
        outreach_run_id=run.id,
        status=status,
        idempotency_key=idempotency_key,
        source=TARGET_SET_SOURCE,
        strategy_version=AUTOPILOT_TARGET_SET_STRATEGY_VERSION,
        target_count=len(target_payloads),
        included_target_count=sum(1 for payload in target_payloads if payload["status"] == TARGET_INCLUDED),
        blocked_target_count=sum(1 for payload in target_payloads if payload["status"] == TARGET_BLOCKED),
        review_required_target_count=sum(1 for payload in target_payloads if payload["status"] == TARGET_REVIEW_REQUIRED),
        missing_context_target_count=sum(1 for payload in target_payloads if payload["status"] == TARGET_MISSING_CONTEXT),
        side_effect_counts_json=side_effect_counts,
        forbidden_side_effects_confirmed=side_effects_confirmed,
        created_by_operator_id=created_by_operator_id,
    )
    db.add(target_set)
    await db.flush()

    for payload in target_payloads:
        dealer = payload["dealer"]
        db.add(
            AutopilotDealerTarget(
                target_set_id=target_set.id,
                dealer_id=dealer.id,
                dealer_name=dealer.rooftop_name or dealer.primary_domain or f"Dealer #{dealer.id}",
                channel=payload["channel"],
                recommended_order=payload["recommended_order"],
                status=payload["status"],
                route_priority=payload["route_priority"],
                trust_score=payload["trust_score"],
                launch_eligibility_status=payload["launch_eligibility_status"],
                contact_point_id=payload["contact_point_id"],
                contact_evidence_summary_json=payload["contact_evidence_summary_json"],
                blocking_reasons_json=payload["blocking_reasons_json"],
                warnings_json=payload["warnings_json"],
                metadata_json=payload["metadata_json"],
            )
        )
    await db.flush()
    return target_set, True
