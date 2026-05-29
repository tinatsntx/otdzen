from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import GateStatus
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationRequest,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    VehicleRequest,
)
from services.messaging.template_registry import get_template
from services.orchestrator.autopilot_evidence import (
    build_autopilot_evidence_pack,
    latest_autopilot_outreach_run,
    latest_autopilot_preflight_report,
)


AUTOPILOT_AUTHORIZATION_KIND = "autopilot_outreach_authorization"
READY_STATUS = "ready_for_future_execution_review"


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
    return isinstance(delta, dict) and all(int(count or 0) == 0 for count in delta.values())


def _policy_checked_fingerprint(packet: dict[str, Any]) -> str | None:
    policy = _json_dict(packet.get("policy_decision_json"))
    return (
        policy.get("policy_checked_draft_fingerprint")
        or packet.get("policy_checked_draft_fingerprint")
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
            metadata.get("kind") == AUTOPILOT_AUTHORIZATION_KIND
            and int(metadata.get("activation_request_id") or 0) == activation.id
        ):
            return gate
    return None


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
        if run.status == "expired" or (run.expires_at is not None and run.expires_at <= utc_now()):
            return "expired"
    if any(item.status == "blocked" for item in items):
        return "blocked"
    if any(item.blocking for item in items):
        return "not_ready"
    return READY_STATUS


def _recommended_next_action(status: str, blocking_reasons: list[str], warnings: list[str]) -> str:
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
    return blocking_reasons[0] if blocking_reasons else "Complete the missing pre-execution checklist items before review."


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
    run = staged_run or await latest_autopilot_outreach_run(db, activation_id=activation.id)
    gate = await _autopilot_authorization_gate(db, activation=activation)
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
            "Vehicle request is available." if vehicle_request is not None else "Vehicle request could not be found.",
            source_entity_type="vehicle_request" if vehicle_request is not None else None,
            source_entity_id=vehicle_request.id if vehicle_request is not None else None,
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
            "Kickoff plan JSON is present." if plan else "Kickoff plan has not been prepared.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )
    items.append(
        _item(
            "kickoff_draft_prepared",
            "Kickoff draft",
            "pass" if packet.get("draft_status") == "prepared" else "missing",
            "Kickoff draft is prepared." if packet.get("draft_status") == "prepared" else "Kickoff draft is missing or not prepared.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )

    template_id = packet.get("template_id")
    template_version = packet.get("template_version")
    template_known = False
    if template_id and template_version:
        try:
            template_known = get_template(str(template_id)).template_version == template_version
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
            "Draft fingerprint is present." if draft_fingerprint else "Draft fingerprint is missing.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )
    checked_fingerprint = _policy_checked_fingerprint(packet)
    items.append(
        _item(
            "policy_checked_same_draft_fingerprint",
            "Policy checked fingerprint",
            "pass" if draft_fingerprint and checked_fingerprint == draft_fingerprint else "blocked" if checked_fingerprint else "missing",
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
            "Buyer authorization",
            "pass" if gate is not None and gate.status == GateStatus.APPROVED else "blocked" if gate is not None else "missing",
            "Buyer authorization gate is approved."
            if gate is not None and gate.status == GateStatus.APPROVED
            else "Buyer authorization is missing or not approved.",
            source_entity_type="approval_gate" if gate is not None else None,
            source_entity_id=gate.id if gate is not None else None,
        )
    )
    items.append(
        _item(
            "final_preflight_passed",
            "Final preflight",
            "pass" if preflight is not None and preflight.status == "passed" else "blocked" if preflight is not None else "missing",
            "Latest final preflight passed." if preflight is not None and preflight.status == "passed" else "Latest final preflight is missing or not passed.",
            source_entity_type="autopilot_preflight_report" if preflight is not None else None,
            source_entity_id=preflight.id if preflight is not None else None,
        )
    )
    items.append(
        _item(
            "final_preflight_side_effects_zero",
            "Final preflight side effects",
            "pass" if preflight is not None and preflight.forbidden_side_effects_confirmed and _side_effects_zero(preflight.side_effect_counts_json) else "blocked" if preflight is not None else "missing",
            "Final preflight side-effect delta is zero."
            if preflight is not None and preflight.forbidden_side_effects_confirmed and _side_effects_zero(preflight.side_effect_counts_json)
            else "Final preflight side-effect proof is missing or not zero.",
            source_entity_type="autopilot_preflight_report" if preflight is not None else None,
            source_entity_id=preflight.id if preflight is not None else None,
        )
    )
    items.append(
        _item(
            "staged_run_exists",
            "Staged run",
            "pass" if run is not None else "missing",
            "Staged run exists." if run is not None else "No staged Autopilot run exists yet.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    items.append(
        _item(
            "staged_run_status_staged",
            "Staged run status",
            "pass" if run is not None and run.status == "staged" else "blocked" if run is not None else "missing",
            "Staged run status is staged." if run is not None and run.status == "staged" else "Staged run is missing or no longer staged.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    run_not_expired = run is not None and run.status != "expired" and (run.expires_at is None or run.expires_at > generated_at)
    items.append(
        _item(
            "staged_run_not_expired",
            "Staged run freshness",
            "pass" if run_not_expired else "blocked" if run is not None else "missing",
            "Staged run has not expired." if run_not_expired else "Staged run is missing or expired.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    items.append(
        _item(
            "staged_run_side_effects_zero",
            "Staged run side effects",
            "pass" if run is not None and run.forbidden_side_effects_confirmed and _side_effects_zero(run.side_effect_counts_json) else "blocked" if run is not None else "missing",
            "Staged run side-effect delta is zero."
            if run is not None and run.forbidden_side_effects_confirmed and _side_effects_zero(run.side_effect_counts_json)
            else "Staged run side-effect proof is missing or not zero.",
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )
    items.append(
        _item(
            "launch_eligibility_eligible",
            "Launch eligibility",
            "pass" if launch_eligibility.get("allowed") is True and launch_eligibility.get("status") == "eligible" else "blocked" if launch_eligibility else "missing",
            "Launch eligibility is eligible for staged review."
            if launch_eligibility.get("allowed") is True and launch_eligibility.get("status") == "eligible"
            else "Launch eligibility is missing or not eligible.",
            source_entity_type="autopilot_launch_eligibility_rule" if launch_eligibility.get("matched_rule_id") else None,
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
            "Evidence pack can be generated." if evidence_available else "Evidence pack cannot be generated yet.",
            source_entity_type="autopilot_activation_request",
            source_entity_id=activation.id,
        )
    )

    status = _final_status(activation=activation, run=run, items=items)
    ready = status == READY_STATUS
    side_effects_confirmed = all(
        item.status == "pass"
        for item in items
        if item.key in {"final_preflight_side_effects_zero", "staged_run_side_effects_zero"}
    )
    blocking_reasons = [item.summary for item in items if item.blocking]
    warnings = [
        item.summary
        for item in items
        if item.status == "warning"
    ]
    return {
        "activation_request_id": activation.id,
        "vehicle_request_id": activation.vehicle_request_id,
        "staged_run_id": run.id if run is not None else None,
        "status": status,
        "ready": ready,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "checklist": [item.to_payload() for item in items],
        "recommended_next_action": _recommended_next_action(status, blocking_reasons, warnings),
        "generated_at": generated_at.isoformat(),
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": side_effects_confirmed,
    }
