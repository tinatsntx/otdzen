from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import GateStatus, GateType
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationRequest,
    AutopilotDealerTargetSet,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    ContactDiscoveryAttempt,
    Conversation,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from services.messaging.template_registry import get_template
from services.orchestrator.autopilot_approval_digest import (
    AUTOPILOT_DISPATCH_APPROVAL_KIND,
)
from services.orchestrator.autopilot_evidence import (
    build_autopilot_evidence_pack,
    latest_autopilot_outreach_run,
    latest_autopilot_preflight_report,
)


AUTOPILOT_AUTHORIZATION_KIND = "autopilot_outreach_authorization"
AUTOPILOT_TARGET_SET_REVIEW_KIND = "autopilot_dealer_target_set_review"
AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND = "autopilot_target_envelope_review"
AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS = "policy_safe_outreach_ready"
READY_STATUS = "ready_for_future_execution_review"

FINAL_OUTREACH_SIDE_EFFECT_MODELS: dict[str, Any] = {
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


@dataclass(frozen=True)
class ReadinessItem:
    key: str
    label: str
    status: str
    blocking: bool
    summary: str
    source_entity_type: str | None = None
    source_entity_id: int | str | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "blocking": self.blocking,
            "summary": self.summary,
        }
        if self.source_entity_type is not None:
            payload["source_entity_type"] = self.source_entity_type
        if self.source_entity_id is not None:
            payload["source_entity_id"] = self.source_entity_id
        return payload


def _item(
    key: str,
    label: str,
    status: str,
    summary: str,
    *,
    blocking: bool | None = None,
    source_entity_type: str | None = None,
    source_entity_id: int | str | None = None,
) -> ReadinessItem:
    return ReadinessItem(
        key=key,
        label=label,
        status=status,
        blocking=status != "pass" if blocking is None else blocking,
        summary=summary,
        source_entity_type=source_entity_type,
        source_entity_id=source_entity_id,
    )


def _json_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _side_effects_zero(value: Any) -> bool:
    payload = _json_dict(value)
    if payload.get("all_zero") is True:
        return True
    delta = payload.get("delta")
    return isinstance(delta, dict) and all(
        int(count or 0) == 0 for count in delta.values()
    )


async def _final_side_effect_counts(db: AsyncSession) -> dict[str, int]:
    if not FINAL_OUTREACH_SIDE_EFFECT_MODELS:
        return {}

    queries = [
        select(literal(name).label("name"), func.count(model.id).label("c"))
        for name, model in FINAL_OUTREACH_SIDE_EFFECT_MODELS.items()
    ]
    stmt = union_all(*queries)
    result = await db.execute(stmt)
    return {row.name: int(row.c) for row in result.all()}


def _final_side_effect_delta(
    before: dict[str, int], after: dict[str, int]
) -> dict[str, Any]:
    delta = {
        name: int(after.get(name, 0)) - int(before.get(name, 0))
        for name in sorted(set(before) | set(after))
    }
    return {
        "before": before,
        "after": after,
        "delta": delta,
        "all_zero": all(count == 0 for count in delta.values()),
    }


def _policy_checked_fingerprint(packet: dict[str, Any]) -> str | None:
    policy = _json_dict(packet.get("policy_decision_json"))
    return policy.get("policy_checked_draft_fingerprint") or packet.get(
        "policy_checked_draft_fingerprint"
    )


def _launch_eligibility_payload(
    preflight: AutopilotPreflightReport | None,
    run: AutopilotOutreachRun | None,
) -> dict[str, Any]:
    sources: list[dict[str, Any]] = []
    if preflight is not None:
        readiness = _json_dict(preflight.readiness_snapshot_json)
        launch = _json_dict(readiness.get("launch_eligibility"))
        if launch:
            sources.append(launch)
    if run is not None:
        dealer_plan = _json_dict(run.dealer_channel_plan_json)
        launch = _json_dict(dealer_plan.get("launch_eligibility"))
        if launch:
            sources.append(launch)
        revalidation = _json_dict(dealer_plan.get("last_revalidation"))
        latest_launch = _json_dict(revalidation.get("launch_eligibility"))
        if latest_launch:
            sources.append(latest_launch)
    return sources[-1] if sources else {}


async def _autopilot_authorization_gate(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
) -> ApprovalGate | None:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == activation.buyer_id,
            ApprovalGate.vehicle_request_id == activation.vehicle_request_id,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    for gate in result.scalars().all():
        metadata = _json_dict(gate.metadata_json)
        if (
            metadata.get("kind")
            in {
                AUTOPILOT_AUTHORIZATION_KIND,
                AUTOPILOT_DISPATCH_APPROVAL_KIND,
            }
            and int(metadata.get("activation_request_id") or 0) == activation.id
        ):
            return gate
    return None


async def _latest_target_set_for_run(
    db: AsyncSession,
    *,
    outreach_run_id: int,
) -> AutopilotDealerTargetSet | None:
    result = await db.execute(
        select(AutopilotDealerTargetSet)
        .where(AutopilotDealerTargetSet.outreach_run_id == outreach_run_id)
        .order_by(
            AutopilotDealerTargetSet.created_at.desc(),
            AutopilotDealerTargetSet.id.desc(),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _latest_envelope_set_for_target_set(
    db: AsyncSession,
    *,
    target_set_id: int,
) -> AutopilotTargetEnvelopeSet | None:
    result = await db.execute(
        select(AutopilotTargetEnvelopeSet)
        .where(AutopilotTargetEnvelopeSet.target_set_id == target_set_id)
        .order_by(
            AutopilotTargetEnvelopeSet.created_at.desc(),
            AutopilotTargetEnvelopeSet.id.desc(),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _envelopes_for_set(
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


async def _metadata_review_gate(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int,
    kind: str,
    id_key: str,
    entity_id: int,
) -> ApprovalGate | None:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == buyer_id,
            ApprovalGate.vehicle_request_id == vehicle_request_id,
            ApprovalGate.gate_type == GateType.OUTBOUND_MESSAGE,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    for gate in result.scalars().all():
        metadata = _json_dict(gate.metadata_json)
        if metadata.get("kind") == kind and int(metadata.get(id_key) or 0) == int(
            entity_id
        ):
            return gate
    return None


def _status_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value or "")


def _review_status(gate: ApprovalGate | None) -> str:
    if gate is None:
        return "not_requested"
    status = _status_value(gate.status)
    if status == GateStatus.APPROVED.value:
        return "approved"
    if status == GateStatus.REJECTED.value:
        return "rejected"
    return status or "pending"


def _autopilot_authorization_snapshot(
    activation: AutopilotActivationRequest,
) -> dict[str, Any]:
    plan = _json_dict(activation.kickoff_plan_json)
    return _json_dict(plan.get("autopilot_authorization"))


def _autopilot_outreach_authorization_status(
    *,
    activation: AutopilotActivationRequest,
    gate: ApprovalGate | None,
) -> str:
    if gate is not None:
        gate_status = _status_value(gate.status)
        if gate_status == GateStatus.APPROVED.value:
            return "approved_no_outreach_started"
        if gate_status == GateStatus.PENDING.value:
            return "pending_buyer_authorization"
        if gate_status == GateStatus.REJECTED.value:
            return "rejected_or_on_hold"
        return gate_status or "authorization_not_requested"
    snapshot_status = str(
        _autopilot_authorization_snapshot(activation).get("status") or ""
    ).strip()
    return snapshot_status or "authorization_not_requested"


def _autopilot_outreach_authorization_satisfied(status: str | None) -> bool:
    return status in {
        AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS,
        "approved_no_outreach_started",
    }


def _final_status(
    *,
    activation: AutopilotActivationRequest,
    run: AutopilotOutreachRun | None,
    items: list[ReadinessItem],
) -> str:
    if activation.status == "cancelled":
        return "cancelled"
    if run is not None:
        if run.status == "cancelled":
            return "cancelled"
        if run.status == "expired" or (
            run.expires_at is not None and run.expires_at <= utc_now()
        ):
            return "expired"
    if any(item.status == "blocked" for item in items):
        return "blocked"
    if any(item.blocking for item in items):
        return "not_ready"
    return READY_STATUS


def _recommended_next_action(
    status: str, blocking_reasons: list[str], warnings: list[str]
) -> str:
    if status == READY_STATUS:
        return "Review this staged run as ready for a future execution milestone. No outbound action has been performed."
    if status == "expired":
        return "Create a fresh staged review record after rerunning final preflight. Do not use the expired staged run."
    if status == "cancelled":
        return "Keep this activation on hold or restart the Autopilot pre-outreach chain when the buyer is ready."
    if status == "blocked":
        return (
            blocking_reasons[0]
            if blocking_reasons
            else "Resolve the blocking policy, authorization, launch, or side-effect issue before continuing."
        )
    if warnings:
        return warnings[0]
    return (
        blocking_reasons[0]
        if blocking_reasons
        else "Complete the missing pre-execution checklist items before review."
    )


async def build_autopilot_execution_readiness(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    staged_run: AutopilotOutreachRun | None = None,
) -> dict[str, Any]:
    generated_at = utc_now()
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    plan = _json_dict(activation.kickoff_plan_json)
    packet = _json_dict(plan.get("kickoff_draft_packet"))
    preflight = await latest_autopilot_preflight_report(db, activation_id=activation.id)
    run = staged_run or await latest_autopilot_outreach_run(
        db, activation_id=activation.id
    )
    gate = await _autopilot_authorization_gate(db, activation=activation)
    authorization_status = _autopilot_outreach_authorization_status(
        activation=activation, gate=gate
    )
    authorization_satisfied = _autopilot_outreach_authorization_satisfied(
        authorization_status
    )
    readiness_snapshot = _json_dict(activation.readiness_snapshot_json)
    launch_eligibility = _launch_eligibility_payload(preflight, run)

    items: list[ReadinessItem] = [
        _item(
            "activation_request_exists",
            "Activation request",
            "pass",
            "Autopilot activation request exists.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    ]

    items.append(
        _item(
            "vehicle_request_exists",
            "Vehicle request",
            "pass" if vehicle_request is not None else "missing",
            "Vehicle request is available."
            if vehicle_request is not None
            else "Vehicle request could not be found.",
            source_entity_type="vehicle_request"
            if vehicle_request is not None
            else None,
            source_entity_id=vehicle_request.id
            if vehicle_request is not None
            else None,
        )
    )
    items.append(
        _item(
            "autopilot_readiness_passed",
            "Autopilot readiness",
            "pass" if readiness_snapshot.get("ready") is True else "missing",
            "Initial Autopilot readiness snapshot passed."
            if readiness_snapshot.get("ready") is True
            else "Initial Autopilot readiness snapshot is missing or not ready.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )
    items.append(
        _item(
            "kickoff_plan_prepared",
            "Kickoff plan",
            "pass" if bool(plan) else "missing",
            "Kickoff plan JSON is present."
            if plan
            else "Kickoff plan has not been prepared.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )
    items.append(
        _item(
            "kickoff_draft_prepared",
            "Kickoff draft",
            "pass" if packet.get("draft_status") == "prepared" else "missing",
            "Kickoff draft is prepared."
            if packet.get("draft_status") == "prepared"
            else "Kickoff draft is missing or not prepared.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )

    template_id = packet.get("template_id")
    template_version = packet.get("template_version")
    template_known = False
    if template_id and template_version:
        try:
            template_known = (
                get_template(str(template_id)).template_version == template_version
            )
        except KeyError:
            template_known = False
    items.append(
        _item(
            "kickoff_draft_template_metadata_present",
            "Draft template metadata",
            "pass" if template_known else "blocked" if template_id else "missing",
            "Kickoff draft template metadata matches the static registry."
            if template_known
            else "Kickoff draft template metadata is missing or unknown.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )

    draft_fingerprint = packet.get("draft_fingerprint")
    items.append(
        _item(
            "kickoff_draft_fingerprint_present",
            "Draft fingerprint",
            "pass" if draft_fingerprint else "missing",
            "Draft fingerprint is present."
            if draft_fingerprint
            else "Draft fingerprint is missing.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )
    checked_fingerprint = _policy_checked_fingerprint(packet)
    items.append(
        _item(
            "policy_checked_same_draft_fingerprint",
            "Policy checked fingerprint",
            "pass"
            if draft_fingerprint and checked_fingerprint == draft_fingerprint
            else "blocked"
            if checked_fingerprint
            else "missing",
            "Policy checked the same draft fingerprint."
            if draft_fingerprint and checked_fingerprint == draft_fingerprint
            else "Policy check metadata does not match the prepared draft fingerprint.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )

    items.append(
        _item(
            "buyer_authorization_approved",
            "Outreach authorization",
            "pass"
            if authorization_satisfied
            else "blocked"
            if gate is not None or authorization_status != "authorization_not_requested"
            else "missing",
            "Automated policy review cleared policy-safe outreach."
            if authorization_status == AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS
            else "Buyer authorization gate is approved."
            if authorization_status == "approved_no_outreach_started"
            else "Autopilot outreach authorization is missing or not satisfied.",
            source_entity_type="approval_gate" if gate is not None else None,
            source_entity_id=gate.id if gate is not None else None,
        )
    )
    items.append(
        _item(
            "final_preflight_passed",
            "Final preflight",
            "pass"
            if preflight is not None and preflight.status == "passed"
            else "blocked"
            if preflight is not None
            else "missing",
            "Latest final preflight passed."
            if preflight is not None and preflight.status == "passed"
            else "Latest final preflight is missing or not passed.",
            source_entity_type="autopilot_preflight_report"
            if preflight is not None
            else None,
            source_entity_id=preflight.id if preflight is not None else None,
        )
    )
    items.append(
        _item(
            "final_preflight_side_effects_zero",
            "Final preflight side effects",
            "pass"
            if preflight is not None
            and preflight.forbidden_side_effects_confirmed
            and _side_effects_zero(preflight.side_effect_counts_json)
            else "blocked"
            if preflight is not None
            else "missing",
            "Final preflight side-effect delta is zero."
            if preflight is not None
            and preflight.forbidden_side_effects_confirmed
            and _side_effects_zero(preflight.side_effect_counts_json)
            else "Final preflight side-effect proof is missing or not zero.",
            source_entity_type="autopilot_preflight_report"
            if preflight is not None
            else None,
            source_entity_id=preflight.id if preflight is not None else None,
        )
    )
    items.append(
        _item(
            "staged_run_exists",
            "Staged run",
            "pass" if run is not None else "missing",
            "Staged run exists."
            if run is not None
            else "No staged Autopilot run exists yet.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    items.append(
        _item(
            "staged_run_status_staged",
            "Staged run status",
            "pass"
            if run is not None and run.status == "staged"
            else "blocked"
            if run is not None
            else "missing",
            "Staged run status is staged."
            if run is not None and run.status == "staged"
            else "Staged run is missing or no longer staged.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    run_not_expired = (
        run is not None
        and run.status != "expired"
        and (run.expires_at is None or run.expires_at > generated_at)
    )
    items.append(
        _item(
            "staged_run_not_expired",
            "Staged run freshness",
            "pass" if run_not_expired else "blocked" if run is not None else "missing",
            "Staged run has not expired."
            if run_not_expired
            else "Staged run is missing or expired.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    items.append(
        _item(
            "staged_run_side_effects_zero",
            "Staged run side effects",
            "pass"
            if run is not None
            and run.forbidden_side_effects_confirmed
            and _side_effects_zero(run.side_effect_counts_json)
            else "blocked"
            if run is not None
            else "missing",
            "Staged run side-effect delta is zero."
            if run is not None
            and run.forbidden_side_effects_confirmed
            and _side_effects_zero(run.side_effect_counts_json)
            else "Staged run side-effect proof is missing or not zero.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    items.append(
        _item(
            "launch_eligibility_eligible",
            "Launch eligibility",
            "pass"
            if launch_eligibility.get("allowed") is True
            and launch_eligibility.get("status") == "eligible"
            else "blocked"
            if launch_eligibility
            else "missing",
            "Launch eligibility is eligible for staged review."
            if launch_eligibility.get("allowed") is True
            and launch_eligibility.get("status") == "eligible"
            else "Launch eligibility is missing or not eligible.",
            source_entity_type="autopilot_launch_eligibility_rule"
            if launch_eligibility.get("matched_rule_id")
            else None,
            source_entity_id=launch_eligibility.get("matched_rule_id"),
        )
    )

    evidence_available = False
    try:
        await build_autopilot_evidence_pack(db, activation=activation, staged_run=run)
        evidence_available = True
    except Exception:
        evidence_available = False
    items.append(
        _item(
            "evidence_pack_available",
            "Evidence pack",
            "pass" if evidence_available else "missing",
            "Evidence pack can be generated."
            if evidence_available
            else "Evidence pack cannot be generated yet.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )

    status = _final_status(activation=activation, run=run, items=items)
    ready = status == READY_STATUS
    side_effects_confirmed = all(
        item.status == "pass"
        for item in items
        if item.key
        in {"final_preflight_side_effects_zero", "staged_run_side_effects_zero"}
    )
    blocking_reasons = [item.summary for item in items if item.blocking]
    warnings = [item.summary for item in items if item.status == "warning"]
    return {
        "activation_request_id": activation.id,
        "vehicle_request_id": activation.vehicle_request_id,
        "staged_run_id": run.id if run is not None else None,
        "status": status,
        "ready": ready,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "checklist": [item.to_payload() for item in items],
        "recommended_next_action": _recommended_next_action(
            status, blocking_reasons, warnings
        ),
        "generated_at": generated_at.isoformat(),
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": side_effects_confirmed,
    }


def _item_from_payload(
    payload: dict[str, Any],
    *,
    key: str,
    fallback_label: str,
) -> ReadinessItem:
    return _item(
        key,
        str(payload.get("label") or fallback_label),
        str(payload.get("status") or "missing"),
        str(payload.get("summary") or f"{fallback_label} is missing."),
        blocking=bool(payload.get("blocking", True)),
        source_entity_type=payload.get("source_entity_type"),
        source_entity_id=payload.get("source_entity_id"),
    )


def _base_item(base_items: dict[str, dict[str, Any]], key: str) -> dict[str, Any]:
    return base_items.get(
        key,
        {
            "key": key,
            "status": "missing",
            "blocking": True,
            "summary": f"{key} is missing.",
        },
    )


def _final_readiness_status(
    *,
    run: AutopilotOutreachRun,
    items: list[ReadinessItem],
) -> str:
    if run.status == "cancelled":
        return "cancelled"
    if run.status == "expired" or (
        run.expires_at is not None and run.expires_at <= utc_now()
    ):
        return "expired"
    if any(item.status == "blocked" for item in items):
        return "blocked"
    if any(item.blocking for item in items):
        return "not_ready"
    return READY_STATUS


def _final_recommended_next_action(
    status: str, blocking_reasons: list[str], warnings: list[str]
) -> str:
    if status == READY_STATUS:
        return "Ready for future execution review. This gate did not contact dealers or create outbound records."
    if status == "expired":
        return "Create a fresh staged run and rerun final checks before any future execution milestone."
    if status == "cancelled":
        return "This staged run is cancelled. Keep it on hold or restart the pre-outreach chain."
    if status == "blocked":
        return (
            blocking_reasons[0]
            if blocking_reasons
            else "Resolve the blocking authorization, policy, launch, review, or side-effect issue."
        )
    return (
        blocking_reasons[0]
        if blocking_reasons
        else "Complete the missing final readiness checklist items."
    )


def _policy_checks_recorded(envelopes: list[AutopilotTargetEnvelope]) -> bool:
    if not envelopes:
        return False
    for envelope in envelopes:
        policy = _json_dict(envelope.policy_decision_json)
        if policy.get("allowed") is not True:
            return False
        checked_fingerprint = str(
            policy.get("policy_checked_draft_fingerprint") or ""
        ).strip()
        current_fingerprint = str(envelope.draft_fingerprint or "").strip()
        if (
            not checked_fingerprint
            or not current_fingerprint
            or checked_fingerprint != current_fingerprint
        ):
            return False
    return True


async def evaluate_autopilot_final_outreach_readiness(
    db: AsyncSession,
    *,
    outreach_run_id: int,
) -> dict[str, Any] | None:
    before_counts = await _final_side_effect_counts(db)
    generated_at = utc_now()
    run = await db.get(AutopilotOutreachRun, outreach_run_id)
    if run is None:
        return None
    activation = await db.get(AutopilotActivationRequest, run.activation_request_id)
    if activation is None:
        return None

    base = await build_autopilot_execution_readiness(
        db, activation=activation, staged_run=run
    )
    base_items = {
        str(item.get("key")): item
        for item in base.get("checklist", [])
        if isinstance(item, dict)
    }
    target_set = await _latest_target_set_for_run(db, outreach_run_id=run.id)
    legacy_target_gate = (
        await _metadata_review_gate(
            db,
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            kind=AUTOPILOT_TARGET_SET_REVIEW_KIND,
            id_key="target_set_id",
            entity_id=target_set.id,
        )
        if target_set is not None
        else None
    )
    envelope_set = (
        await _latest_envelope_set_for_target_set(db, target_set_id=target_set.id)
        if target_set is not None
        else None
    )
    envelopes = (
        await _envelopes_for_set(db, envelope_set_id=envelope_set.id)
        if envelope_set is not None
        else []
    )
    plan_gate = (
        await _metadata_review_gate(
            db,
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            kind=AUTOPILOT_DISPATCH_APPROVAL_KIND,
            id_key="envelope_set_id",
            entity_id=envelope_set.id,
        )
        if envelope_set is not None
        else None
    )
    legacy_envelope_gate = (
        await _metadata_review_gate(
            db,
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            kind=AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND,
            id_key="envelope_set_id",
            entity_id=envelope_set.id,
        )
        if envelope_set is not None
        else None
    )
    target_gate = plan_gate or legacy_target_gate
    envelope_gate = plan_gate or legacy_envelope_gate

    target_review_status = _review_status(target_gate)
    envelope_review_status = _review_status(envelope_gate)
    target_side_effects_zero = (
        target_set is not None
        and bool(target_set.forbidden_side_effects_confirmed)
        and _side_effects_zero(target_set.side_effect_counts_json)
    )
    envelope_side_effects_zero = (
        envelope_set is not None
        and bool(envelope_set.forbidden_side_effects_confirmed)
        and _side_effects_zero(envelope_set.side_effect_counts_json)
    )
    envelope_prepared = (
        envelope_set is not None
        and envelope_set.status == "prepared"
        and int(envelope_set.prepared_count or 0) > 0
        and int(envelope_set.blocked_count or 0) == 0
        and int(envelope_set.missing_context_count or 0) == 0
    )

    items: list[ReadinessItem] = [
        _item(
            "outreach_run_exists",
            "Outreach run",
            "pass",
            "Staged run record exists.",
            source_entity_type="autopilot_outreach_run",
            source_entity_id=run.id,
        ),
        _item(
            "outreach_run_status_staged",
            "Outreach run status",
            "pass" if run.status == "staged" else "blocked",
            "Outreach run is staged."
            if run.status == "staged"
            else "Outreach run is not staged.",
            source_entity_type="autopilot_outreach_run",
            source_entity_id=run.id,
        ),
        _item_from_payload(
            _base_item(base_items, "activation_request_exists"),
            key="activation_request_exists",
            fallback_label="Activation request",
        ),
        _item_from_payload(
            _base_item(base_items, "vehicle_request_exists"),
            key="vehicle_request_exists",
            fallback_label="Vehicle request",
        ),
        _item_from_payload(
            _base_item(base_items, "kickoff_draft_prepared"),
            key="kickoff_draft_prepared",
            fallback_label="Kickoff draft",
        ),
        _item_from_payload(
            _base_item(base_items, "kickoff_draft_template_metadata_present"),
            key="kickoff_draft_template_metadata_present",
            fallback_label="Draft template metadata",
        ),
        _item_from_payload(
            _base_item(base_items, "kickoff_draft_fingerprint_present"),
            key="kickoff_draft_fingerprint_present",
            fallback_label="Draft fingerprint",
        ),
        _item_from_payload(
            _base_item(base_items, "policy_checked_same_draft_fingerprint"),
            key="policy_checked_same_draft_fingerprint",
            fallback_label="Policy checked fingerprint",
        ),
        _item_from_payload(
            _base_item(base_items, "buyer_authorization_approved"),
            key="buyer_outreach_authorization_approved",
            fallback_label="Buyer outreach authorization",
        ),
        _item_from_payload(
            _base_item(base_items, "final_preflight_passed"),
            key="final_preflight_passed",
            fallback_label="Final preflight",
        ),
        _item_from_payload(
            _base_item(base_items, "final_preflight_side_effects_zero"),
            key="final_preflight_side_effects_zero",
            fallback_label="Final preflight side effects",
        ),
        _item_from_payload(
            _base_item(base_items, "launch_eligibility_eligible"),
            key="launch_eligibility_eligible",
            fallback_label="Launch eligibility",
        ),
        _item(
            "dealer_target_set_exists",
            "Dealer target set",
            "pass" if target_set is not None else "missing",
            "Dealer target set exists."
            if target_set is not None
            else "Dealer target set is missing.",
            source_entity_type="autopilot_dealer_target_set"
            if target_set is not None
            else None,
            source_entity_id=target_set.id if target_set is not None else None,
        ),
        _item(
            "dealer_target_set_ready_or_reviewable",
            "Dealer target set readiness",
            "pass"
            if target_set is not None
            and target_set.status == "ready"
            and target_side_effects_zero
            else "blocked"
            if target_set is not None
            else "missing",
            "Dealer target set is ready and has zero side-effect proof."
            if target_set is not None
            and target_set.status == "ready"
            and target_side_effects_zero
            else "Dealer target set is missing, blocked, stale, or lacks zero side-effect proof.",
            source_entity_type="autopilot_dealer_target_set"
            if target_set is not None
            else None,
            source_entity_id=target_set.id if target_set is not None else None,
        ),
        _item(
            "buyer_target_set_review_approved",
            "Buyer dealer-target review",
            "pass"
            if target_gate is not None and target_gate.status == GateStatus.APPROVED
            else "blocked"
            if target_set is not None
            else "missing",
            "Buyer approved the dealer target set."
            if target_gate is not None and target_gate.status == GateStatus.APPROVED
            else "Buyer dealer-target review is missing, pending, or rejected.",
            source_entity_type="approval_gate" if target_gate is not None else None,
            source_entity_id=target_gate.id if target_gate is not None else None,
        ),
        _item(
            "target_envelope_set_exists",
            "Target envelope set",
            "pass" if envelope_set is not None else "missing",
            "Target envelope set exists."
            if envelope_set is not None
            else "Target envelope set is missing.",
            source_entity_type="autopilot_target_envelope_set"
            if envelope_set is not None
            else None,
            source_entity_id=envelope_set.id if envelope_set is not None else None,
        ),
        _item(
            "target_envelope_set_prepared",
            "Target envelope set prepared",
            "pass"
            if envelope_prepared and envelope_side_effects_zero
            else "blocked"
            if envelope_set is not None
            else "missing",
            "Target envelope set is prepared with zero side-effect proof."
            if envelope_prepared and envelope_side_effects_zero
            else "Target envelope set is missing, blocked, incomplete, or lacks zero side-effect proof.",
            source_entity_type="autopilot_target_envelope_set"
            if envelope_set is not None
            else None,
            source_entity_id=envelope_set.id if envelope_set is not None else None,
        ),
        _item(
            "target_envelope_policy_checks_passed_or_recorded",
            "Target envelope policy checks",
            "pass"
            if _policy_checks_recorded(envelopes) and envelope_prepared
            else "blocked"
            if envelope_set is not None
            else "missing",
            "Each target envelope has policy-check metadata recorded."
            if _policy_checks_recorded(envelopes) and envelope_prepared
            else "Target envelope policy-check metadata is missing or blocked.",
            source_entity_type="autopilot_target_envelope_set"
            if envelope_set is not None
            else None,
            source_entity_id=envelope_set.id if envelope_set is not None else None,
        ),
        _item(
            "buyer_target_envelope_review_approved",
            "Buyer message-preview review",
            "pass"
            if envelope_gate is not None and envelope_gate.status == GateStatus.APPROVED
            else "blocked"
            if envelope_set is not None
            else "missing",
            "Buyer approved the target envelope previews."
            if envelope_gate is not None and envelope_gate.status == GateStatus.APPROVED
            else "Buyer target-envelope review is missing, pending, or rejected.",
            source_entity_type="approval_gate" if envelope_gate is not None else None,
            source_entity_id=envelope_gate.id if envelope_gate is not None else None,
        ),
        _item_from_payload(
            _base_item(base_items, "evidence_pack_available"),
            key="evidence_pack_available",
            fallback_label="Evidence pack",
        ),
    ]

    after_counts = await _final_side_effect_counts(db)
    side_effect_counts = _final_side_effect_delta(before_counts, after_counts)
    side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    items.append(
        _item(
            "no_outbound_side_effects_zero",
            "No-outbound proof",
            "pass" if side_effects_confirmed else "blocked",
            "Final readiness evaluation created no outbound/channel records."
            if side_effects_confirmed
            else "Final readiness evaluation changed forbidden outbound/channel table counts.",
            source_entity_type="autopilot_outreach_run",
            source_entity_id=run.id,
        )
    )

    status = _final_readiness_status(run=run, items=items)
    ready = status == READY_STATUS
    blocking_reasons = [item.summary for item in items if item.blocking]
    warnings = [item.summary for item in items if item.status == "warning"]
    summary = {
        "activation_status": activation.status,
        "outreach_run_status": run.status,
        "buyer_outreach_authorization_status": _base_item(
            base_items, "buyer_authorization_approved"
        ).get("status"),
        "final_preflight_status": _base_item(base_items, "final_preflight_passed").get(
            "status"
        ),
        "launch_eligibility_status": _base_item(
            base_items, "launch_eligibility_eligible"
        ).get("status"),
        "dealer_target_set_status": target_set.status
        if target_set is not None
        else "missing",
        "buyer_target_set_review_status": target_review_status,
        "target_envelope_set_status": envelope_set.status
        if envelope_set is not None
        else "missing",
        "buyer_target_envelope_review_status": envelope_review_status,
        "buyer_outreach_plan_approval_status": _review_status(plan_gate),
        "target_set_id": target_set.id if target_set is not None else None,
        "target_envelope_set_id": envelope_set.id if envelope_set is not None else None,
        "target_set_review_gate_id": target_gate.id
        if target_gate is not None
        else None,
        "target_envelope_review_gate_id": envelope_gate.id
        if envelope_gate is not None
        else None,
        "outreach_plan_approval_gate_id": plan_gate.id
        if plan_gate is not None
        else None,
    }

    return {
        "activation_request_id": activation.id,
        "vehicle_request_id": run.vehicle_request_id,
        "staged_run_id": run.id,
        "status": status,
        "ready": ready,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "checklist": [item.to_payload() for item in items],
        "recommended_next_action": _final_recommended_next_action(
            status, blocking_reasons, warnings
        ),
        "generated_at": generated_at.isoformat(),
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": side_effects_confirmed,
        "side_effect_counts": side_effect_counts,
        "summary": summary,
    }
