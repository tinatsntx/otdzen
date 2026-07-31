from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import GateStatus, GateType, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationRequest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    Quote,
    VehicleRequest,
)
from services.orchestrator.autopilot_execution_readiness import READY_STATUS, build_autopilot_execution_readiness
from services.orchestrator.autopilot_targeting import (
    TARGET_INCLUDED,
    TARGET_REVIEW_REQUIRED,
    autopilot_targeting_side_effect_counts,
    autopilot_targeting_side_effect_delta,
    load_autopilot_dealer_targets,
)
from services.orchestrator.sourcing import resolve_request_purchase_state
from services.policy.launch_eligibility import (
    AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    evaluate_autopilot_launch_eligibility,
)
from services.policy.middleware import (
    OUTBOUND_MESSAGE_POLICY_VERSION,
    policy_service,
)


AUTOPILOT_TARGET_ENVELOPE_STRATEGY_VERSION = "autopilot-target-envelope-v1"
AUTOPILOT_TARGET_SET_REVIEW_KIND = "autopilot_dealer_target_set_review"
ENVELOPE_SET_PREPARED = "prepared"
ENVELOPE_SET_BLOCKED = "blocked"
ENVELOPE_SET_MISSING_CONTEXT = "missing_context"
ENVELOPE_PREPARED = "prepared"
ENVELOPE_BLOCKED = "blocked"
ENVELOPE_MISSING_CONTEXT = "missing_context"
TARGET_ENVELOPE_FORBIDDEN_SIDE_EFFECTS = [
    "no dealer contact by this envelope preview",
    "no email send",
    "no webform submit",
    "no SMS send",
    "no voice call",
    "no live chat",
    "no contact discovery",
    "no conversation bootstrap",
    "no Message row creation",
    "no outbound channel record creation",
    "no money, credit, title, trade, deposit, contract, or signature action",
]


class AutopilotEnvelopeError(ValueError):
    pass


def _json_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _safe_preview(value: Any, *, limit: int = 4000) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return text[:limit]


def _activation_plan(activation: AutopilotActivationRequest) -> dict[str, Any]:
    return _json_dict(activation.kickoff_plan_json)


def _kickoff_draft_packet(activation: AutopilotActivationRequest) -> dict[str, Any]:
    plan = _activation_plan(activation)
    return _json_dict(plan.get("kickoff_draft_packet"))


def _policy_payload(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return value
    return {}


def _stable_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def autopilot_target_envelope_idempotency_key(
    *,
    target_set: AutopilotDealerTargetSet,
    run: AutopilotOutreachRun,
    activation: AutopilotActivationRequest,
    review_gate: ApprovalGate | None,
    packet: dict[str, Any],
) -> str:
    snapshot = {
        "strategy_version": AUTOPILOT_TARGET_ENVELOPE_STRATEGY_VERSION,
        "target_set_id": target_set.id,
        "target_set_status": target_set.status,
        "target_set_updated_at": target_set.updated_at or target_set.created_at,
        "outreach_run_id": run.id,
        "outreach_run_status": run.status,
        "outreach_run_updated_at": run.updated_at or run.created_at or run.staged_at,
        "activation_request_id": activation.id,
        "activation_updated_at": activation.updated_at or activation.created_at,
        "target_review_gate_id": review_gate.id if review_gate is not None else None,
        "target_review_gate_status": (
            review_gate.status.value
            if review_gate is not None and hasattr(review_gate.status, "value")
            else str(review_gate.status)
            if review_gate is not None
            else None
        ),
        "target_review_gate_decided_at": (
            review_gate.decided_at if review_gate is not None else None
        ),
        "template_id": packet.get("template_id"),
        "template_version": packet.get("template_version"),
        "draft_fingerprint": packet.get("draft_fingerprint"),
    }
    digest = hashlib.sha256(_stable_json(snapshot).encode("utf-8")).hexdigest()[:24]
    return f"autopilot-target-envelope:{target_set.id}:{run.id}:{digest}"


async def get_autopilot_target_envelope_set_by_key(
    db: AsyncSession,
    *,
    idempotency_key: str,
) -> AutopilotTargetEnvelopeSet | None:
    result = await db.execute(
        select(AutopilotTargetEnvelopeSet)
        .where(AutopilotTargetEnvelopeSet.idempotency_key == idempotency_key)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def latest_autopilot_target_envelope_set_for_target_set(
    db: AsyncSession,
    *,
    target_set_id: int,
) -> AutopilotTargetEnvelopeSet | None:
    result = await db.execute(
        select(AutopilotTargetEnvelopeSet)
        .where(AutopilotTargetEnvelopeSet.target_set_id == target_set_id)
        .order_by(AutopilotTargetEnvelopeSet.created_at.desc(), AutopilotTargetEnvelopeSet.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def load_autopilot_target_envelopes(
    db: AsyncSession,
    *,
    envelope_set_id: int,
) -> list[AutopilotTargetEnvelope]:
    result = await db.execute(
        select(AutopilotTargetEnvelope)
        .where(AutopilotTargetEnvelope.envelope_set_id == envelope_set_id)
        .order_by(AutopilotTargetEnvelope.id.asc())
    )
    return list(result.scalars().all())


def _target_set_review_gate_matches(gate: ApprovalGate, target_set: AutopilotDealerTargetSet) -> bool:
    metadata = _json_dict(gate.metadata_json)
    return (
        metadata.get("kind") == AUTOPILOT_TARGET_SET_REVIEW_KIND
        and int(metadata.get("target_set_id") or 0) == int(target_set.id or 0)
        and gate.buyer_id == target_set.buyer_id
        and gate.vehicle_request_id == target_set.vehicle_request_id
    )


async def approved_autopilot_target_set_review_gate(
    db: AsyncSession,
    *,
    target_set: AutopilotDealerTargetSet,
) -> ApprovalGate | None:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == target_set.buyer_id,
            ApprovalGate.vehicle_request_id == target_set.vehicle_request_id,
            ApprovalGate.gate_type == GateType.OUTBOUND_MESSAGE,
            ApprovalGate.status == GateStatus.APPROVED,
        )
        .order_by(ApprovalGate.decided_at.desc(), ApprovalGate.id.desc())
    )
    for gate in result.scalars().all():
        if _target_set_review_gate_matches(gate, target_set):
            return gate
    return None


async def _quote_context(db: AsyncSession, *, vehicle_request_id: int) -> dict[str, Any]:
    quote_count = int(
        (
            await db.execute(
                select(func.count(Quote.id)).where(
                    Quote.vehicle_request_id == vehicle_request_id,
                    Quote.status != QuoteStatus.SUPERSEDED,
                )
            )
        ).scalar_one()
        or 0
    )
    verified_quote_count = int(
        (
            await db.execute(
                select(func.count(Quote.id)).where(
                    Quote.vehicle_request_id == vehicle_request_id,
                    Quote.status == QuoteStatus.VERIFIED,
                )
            )
        ).scalar_one()
        or 0
    )
    return {
        "quote_count": quote_count,
        "verified_quote_count": verified_quote_count,
        "quote_data_available": quote_count > 0,
        "verified_quote_available": verified_quote_count > 0,
    }


def _target_selection(target: AutopilotDealerTarget) -> bool:
    return target.status in {TARGET_INCLUDED, TARGET_REVIEW_REQUIRED}


def _envelope_status(
    *,
    policy_allowed: bool,
    launch_allowed: bool,
    subject: str | None,
    body: str | None,
    webform: str | None,
    blocking_reasons: list[str],
) -> str:
    if not subject or not body:
        return ENVELOPE_MISSING_CONTEXT
    if not webform:
        return ENVELOPE_MISSING_CONTEXT
    if blocking_reasons or not policy_allowed or not launch_allowed:
        return ENVELOPE_BLOCKED
    return ENVELOPE_PREPARED


def _envelope_set_status(payloads: list[dict[str, Any]], *, side_effects_confirmed: bool) -> str:
    if not side_effects_confirmed:
        return ENVELOPE_SET_BLOCKED
    if not payloads:
        return ENVELOPE_SET_MISSING_CONTEXT
    if all(payload["status"] == ENVELOPE_MISSING_CONTEXT for payload in payloads):
        return ENVELOPE_SET_MISSING_CONTEXT
    if any(payload["status"] == ENVELOPE_BLOCKED for payload in payloads):
        return ENVELOPE_SET_BLOCKED
    return ENVELOPE_SET_PREPARED


async def build_autopilot_target_envelope_set(
    db: AsyncSession,
    *,
    target_set: AutopilotDealerTargetSet,
    created_by_operator_id: int | None,
    allow_unapproved_target_set: bool = False,
    require_execution_readiness: bool = True,
    launch_disclosure_version: str = AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
) -> tuple[AutopilotTargetEnvelopeSet, bool]:
    run = await db.get(AutopilotOutreachRun, target_set.outreach_run_id)
    if run is None:
        raise AutopilotEnvelopeError("Autopilot staged run not found for this target set.")
    activation = await db.get(AutopilotActivationRequest, target_set.activation_request_id)
    if activation is None:
        raise AutopilotEnvelopeError("Autopilot activation not found for this target set.")
    vehicle_request = await db.get(VehicleRequest, target_set.vehicle_request_id)
    if vehicle_request is None:
        raise AutopilotEnvelopeError("Vehicle request not found for this target set.")
    buyer = await db.get(Buyer, target_set.buyer_id)

    if target_set.outreach_run_id != run.id or run.activation_request_id != activation.id:
        raise AutopilotEnvelopeError("Target set is not aligned with its staged run.")
    if run.vehicle_request_id != vehicle_request.id or activation.vehicle_request_id != vehicle_request.id:
        raise AutopilotEnvelopeError("Target set is not aligned with its vehicle request.")
    if target_set.buyer_id != activation.buyer_id or target_set.buyer_id != vehicle_request.buyer_id:
        raise AutopilotEnvelopeError("Target set is not aligned with the buyer context.")
    if run.status != "staged":
        raise AutopilotEnvelopeError("Only staged outreach runs can prepare target envelopes.")
    if run.expires_at is not None and run.expires_at <= utc_now():
        raise AutopilotEnvelopeError("Expired staged runs cannot prepare target envelopes.")

    review_gate = await approved_autopilot_target_set_review_gate(db, target_set=target_set)
    if review_gate is None and not allow_unapproved_target_set:
        raise AutopilotEnvelopeError("Buyer target-set review must be approved before preparing target envelopes.")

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
            raise AutopilotEnvelopeError(
                "Execution readiness must pass before preparing target envelopes."
            )

    packet = _kickoff_draft_packet(activation)
    if packet.get("draft_status") != "prepared":
        raise AutopilotEnvelopeError("A prepared kickoff draft packet is required before preparing target envelopes.")

    idempotency_key = autopilot_target_envelope_idempotency_key(
        target_set=target_set,
        run=run,
        activation=activation,
        review_gate=review_gate,
        packet=packet,
    )
    existing = await get_autopilot_target_envelope_set_by_key(db, idempotency_key=idempotency_key)
    if existing is not None:
        return existing, False

    before_counts = await autopilot_targeting_side_effect_counts(db)
    targets = [target for target in await load_autopilot_dealer_targets(db, target_set_id=target_set.id) if _target_selection(target)]
    subject = _safe_preview(packet.get("subject"), limit=500)
    body = _safe_preview(packet.get("body_text"), limit=4000)
    webform = _safe_preview(packet.get("webform_message_preview"), limit=2400)
    quote_context = await _quote_context(db, vehicle_request_id=vehicle_request.id)
    purchase_state = await resolve_request_purchase_state(
        vehicle_request,
        db,
        buyer=buyer,
        buyer_loaded=buyer is not None,
    )

    payloads: list[dict[str, Any]] = []
    for target in targets:
        launch = await evaluate_autopilot_launch_eligibility(
            db,
            state_code=purchase_state,
            channel=target.channel,
            disclosure_version=launch_disclosure_version,
        )
        policy = await policy_service.evaluate_outbound_message(
            subject=subject,
            body=body,
            channel=target.channel,
            verified_quote_available=bool(quote_context["verified_quote_available"]),
            quote_data_available=bool(quote_context["quote_data_available"]),
        )
        policy_json = _policy_payload(policy)
        blocking_reasons = [str(reason) for reason in _json_list(target.blocking_reasons_json)]
        warnings = [str(warning) for warning in _json_list(target.warnings_json)]
        if not subject:
            blocking_reasons.append("Kickoff draft is missing a subject preview.")
        if not body:
            blocking_reasons.append("Kickoff draft is missing a body preview.")
        if not webform:
            blocking_reasons.append("Kickoff draft is missing a webform preview.")
        if not policy.allowed:
            blocking_reasons.append(policy.reason or "Policy middleware blocked this target envelope preview.")
        if not launch.allowed:
            blocking_reasons.append(launch.operator_message)
        elif launch.status != "eligible":
            warnings.append(launch.operator_message)

        status = _envelope_status(
            policy_allowed=bool(policy.allowed),
            launch_allowed=bool(launch.allowed),
            subject=subject,
            body=body,
            webform=webform,
            blocking_reasons=blocking_reasons,
        )
        payloads.append(
            {
                "target": target,
                "status": status,
                "subject_preview": subject,
                "body_preview": body,
                "webform_preview": webform,
                "template_id": packet.get("template_id"),
                "template_version": packet.get("template_version"),
                "draft_fingerprint": packet.get("draft_fingerprint"),
                "policy_decision_json": {
                    **policy_json,
                    "policy_version": OUTBOUND_MESSAGE_POLICY_VERSION,
                    "policy_checked_template_id": packet.get("template_id"),
                    "policy_checked_template_version": packet.get("template_version"),
                    "policy_checked_draft_fingerprint": packet.get("draft_fingerprint"),
                    "policy_checked_at": utc_now().isoformat(),
                    "outreach_triggered": False,
                },
                "launch_eligibility_status": launch.status,
                "blocking_reasons_json": blocking_reasons,
                "warnings_json": warnings,
                "metadata_json": {
                    "strategy_version": AUTOPILOT_TARGET_ENVELOPE_STRATEGY_VERSION,
                    "source": "approved_target_set_preview",
                    "target_set_id": target_set.id,
                    "target_id": target.id,
                    "recommended_order": target.recommended_order,
                    "target_status": target.status,
                    "target_review_gate_id": (
                        review_gate.id if review_gate is not None else None
                    ),
                    "activation_request_id": activation.id,
                    "outreach_run_id": run.id,
                    "vehicle_request_id": vehicle_request.id,
                    "quote_context": quote_context,
                    "launch_eligibility": launch.to_payload(),
                    "forbidden_side_effects": TARGET_ENVELOPE_FORBIDDEN_SIDE_EFFECTS,
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                    "raw_contact_value_included": False,
                    "conversation_created": False,
                    "message_created": False,
                    "email_sent": False,
                    "webform_submitted": False,
                    "sms_sent": False,
                    "voice_call_placed": False,
                    "contact_discovery_started": False,
                },
            }
        )

    after_counts = await autopilot_targeting_side_effect_counts(db)
    side_effect_counts = autopilot_targeting_side_effect_delta(before_counts, after_counts)
    side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    if not side_effects_confirmed:
        for payload in payloads:
            payload["status"] = ENVELOPE_BLOCKED
            payload["blocking_reasons_json"].append("Preparing envelope previews changed outbound/channel side-effect counts.")

    status = _envelope_set_status(payloads, side_effects_confirmed=side_effects_confirmed)
    envelope_set = AutopilotTargetEnvelopeSet(
        buyer_id=target_set.buyer_id,
        vehicle_request_id=target_set.vehicle_request_id,
        activation_request_id=target_set.activation_request_id,
        outreach_run_id=target_set.outreach_run_id,
        target_set_id=target_set.id,
        target_review_gate_id=review_gate.id if review_gate is not None else None,
        status=status,
        idempotency_key=idempotency_key,
        envelope_count=len(payloads),
        prepared_count=sum(1 for payload in payloads if payload["status"] == ENVELOPE_PREPARED),
        blocked_count=sum(1 for payload in payloads if payload["status"] == ENVELOPE_BLOCKED),
        missing_context_count=sum(1 for payload in payloads if payload["status"] == ENVELOPE_MISSING_CONTEXT),
        side_effect_counts_json=side_effect_counts,
        forbidden_side_effects_confirmed=side_effects_confirmed,
        created_by_operator_id=created_by_operator_id,
    )
    db.add(envelope_set)
    await db.flush()

    for payload in payloads:
        target = payload["target"]
        db.add(
            AutopilotTargetEnvelope(
                envelope_set_id=envelope_set.id,
                target_id=target.id,
                dealer_id=target.dealer_id,
                dealer_name=target.dealer_name,
                channel=target.channel,
                status=payload["status"],
                subject_preview=payload["subject_preview"],
                body_preview=payload["body_preview"],
                webform_preview=payload["webform_preview"],
                template_id=payload["template_id"],
                template_version=payload["template_version"],
                draft_fingerprint=payload["draft_fingerprint"],
                policy_decision_json=payload["policy_decision_json"],
                launch_eligibility_status=payload["launch_eligibility_status"],
                blocking_reasons_json=payload["blocking_reasons_json"],
                warnings_json=payload["warnings_json"],
                metadata_json=payload["metadata_json"],
            )
        )
    await db.flush()
    return envelope_set, True
