from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import AutopilotPreLiveReleaseCandidateSnapshot
from packages.schemas.core import AutopilotPreLiveRunbookOut
from services.orchestrator.autopilot_pre_live_runbook import build_autopilot_pre_live_runbook


SNAPSHOT_VERSION = "autopilot-pre-live-rc-snapshot-v1"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _json_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _section(payload: dict[str, Any], key: str) -> dict[str, Any]:
    for section in _json_list(payload.get("sections")):
        if isinstance(section, dict) and section.get("key") == key:
            return section
    return {}


def _item(section: dict[str, Any], key: str) -> dict[str, Any]:
    for item in _json_list(section.get("items")):
        if isinstance(item, dict) and item.get("key") == key:
            return item
    return {}


def _snapshot_key(*, fingerprint: str) -> str:
    return f"pre-live-rc-{fingerprint[:16]}"


def _fingerprint_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "snapshot_version": SNAPSHOT_VERSION,
        "status": payload.get("status"),
        "ready_for_go_review": payload.get("ready_for_go_review"),
        "activation_request_id": payload.get("activation_request_id"),
        "staged_run_id": payload.get("staged_run_id"),
        "vehicle_request_id": payload.get("vehicle_request_id"),
        "generated_at": payload.get("generated_at"),
        "sections": payload.get("sections") or [],
        "blockers": payload.get("blockers") or [],
        "warnings": payload.get("warnings") or [],
        "summary": payload.get("summary") or {},
        "safety": {
            "read_only": payload.get("read_only"),
            "non_executing": payload.get("non_executing"),
            "live_outbound_enabled": payload.get("live_outbound_enabled"),
            "external_provider_called": payload.get("external_provider_called"),
            "outbound_record_created": payload.get("outbound_record_created"),
            "outreach_triggered": payload.get("outreach_triggered"),
            "forbidden_side_effects_confirmed": payload.get("forbidden_side_effects_confirmed"),
        },
    }


def build_release_candidate_snapshot_payload(runbook_payload: dict[str, Any]) -> dict[str, Any]:
    provider_registry = _section(runbook_payload, "execution_provider_registry")
    provider_registry_item = _item(provider_registry, "noop_only_registered")
    approval_evidence = _section(runbook_payload, "provider_approval_evidence")
    approval_evidence_item = _item(approval_evidence, "evidence_records_readable")
    ci_eval_gate = _section(runbook_payload, "evaluation_gates")
    final_readiness = _section(runbook_payload, "final_readiness")
    noop_proof = _section(runbook_payload, "no_outbound_proof")
    noop_rehearsal = _item(noop_proof, "noop_execution_report_completed")
    launch_eligibility = _section(runbook_payload, "launch_eligibility")
    no_outbound_item = _item(noop_proof, "final_readiness_no_outbound")

    fingerprint = hashlib.sha256(_canonical_json(_fingerprint_payload(runbook_payload)).encode("utf-8")).hexdigest()
    return {
        "snapshot_key": _snapshot_key(fingerprint=fingerprint),
        "snapshot_version": SNAPSHOT_VERSION,
        "status": str(runbook_payload.get("status") or "unknown"),
        "ready_for_go_review": bool(runbook_payload.get("ready_for_go_review")),
        "activation_request_id": runbook_payload.get("activation_request_id"),
        "outreach_run_id": runbook_payload.get("staged_run_id"),
        "vehicle_request_id": runbook_payload.get("vehicle_request_id"),
        "runbook_generated_at": runbook_payload.get("generated_at"),
        "snapshot_payload_json": runbook_payload,
        "provider_registry_json": {
            "section": provider_registry,
            "registered_provider_names": _json_dict(provider_registry_item.get("details")).get("registered_provider_names", []),
            "contract_version": _json_dict(provider_registry_item.get("details")).get("contract_version"),
        },
        "approval_evidence_summary_json": {
            "section": approval_evidence,
            "record_count": _json_dict(approval_evidence_item.get("details")).get("record_count", 0),
            "accepted_count": _json_dict(approval_evidence_item.get("details")).get("accepted_count", 0),
            "validations": _json_dict(approval_evidence_item.get("details")).get("validations", []),
        },
        "ci_eval_gate_summary_json": {
            "section": ci_eval_gate,
            "gate_count": len(_json_list(ci_eval_gate.get("items"))),
            "blocking_items": [
                item.get("key")
                for item in _json_list(ci_eval_gate.get("items"))
                if isinstance(item, dict) and item.get("blocking") is True
            ],
        },
        "final_readiness_snapshot_json": {"section": final_readiness},
        "noop_rehearsal_snapshot_json": {"item": noop_rehearsal},
        "no_outbound_proof_json": {"section": noop_proof, "final_readiness_item": no_outbound_item},
        "launch_eligibility_snapshot_json": {"section": launch_eligibility},
        "blockers_json": runbook_payload.get("blockers") or [],
        "warnings_json": runbook_payload.get("warnings") or [],
        "fingerprint": fingerprint,
        "read_only": True,
        "immutable": True,
        "live_outbound_enabled": bool(runbook_payload.get("live_outbound_enabled")),
        "external_provider_called": bool(runbook_payload.get("external_provider_called")),
        "outbound_record_created": bool(runbook_payload.get("outbound_record_created")),
        "outreach_triggered": bool(runbook_payload.get("outreach_triggered")),
        "forbidden_side_effects_confirmed": bool(runbook_payload.get("forbidden_side_effects_confirmed")),
    }


def serialize_pre_live_release_candidate_snapshot(
    snapshot: AutopilotPreLiveReleaseCandidateSnapshot,
) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "snapshot_key": snapshot.snapshot_key,
        "snapshot_version": SNAPSHOT_VERSION,
        "status": snapshot.status,
        "ready_for_go_review": snapshot.ready_for_go_review,
        "activation_request_id": snapshot.activation_request_id,
        "outreach_run_id": snapshot.outreach_run_id,
        "staged_run_id": snapshot.outreach_run_id,
        "vehicle_request_id": snapshot.vehicle_request_id,
        "runbook_generated_at": snapshot.runbook_generated_at,
        "snapshot_payload_json": snapshot.snapshot_payload_json or {},
        "provider_registry_json": snapshot.provider_registry_json or {},
        "approval_evidence_summary_json": snapshot.approval_evidence_summary_json or {},
        "ci_eval_gate_summary_json": snapshot.ci_eval_gate_summary_json or {},
        "final_readiness_snapshot_json": snapshot.final_readiness_snapshot_json or {},
        "noop_rehearsal_snapshot_json": snapshot.noop_rehearsal_snapshot_json or {},
        "no_outbound_proof_json": snapshot.no_outbound_proof_json or {},
        "launch_eligibility_snapshot_json": snapshot.launch_eligibility_snapshot_json or {},
        "blockers": snapshot.blockers_json or [],
        "warnings": snapshot.warnings_json or [],
        "fingerprint": snapshot.fingerprint,
        "read_only": snapshot.read_only,
        "immutable": snapshot.immutable,
        "live_outbound_enabled": snapshot.live_outbound_enabled,
        "external_provider_called": snapshot.external_provider_called,
        "outbound_record_created": snapshot.outbound_record_created,
        "outreach_triggered": snapshot.outreach_triggered,
        "forbidden_side_effects_confirmed": snapshot.forbidden_side_effects_confirmed,
        "created_by_operator_id": snapshot.created_by_operator_id,
        "created_at": snapshot.created_at,
    }


async def create_pre_live_release_candidate_snapshot(
    db: AsyncSession,
    *,
    activation_id: int | None = None,
    outreach_run_id: int | None = None,
    operator_user_id: int | None = None,
) -> dict[str, Any]:
    runbook = await build_autopilot_pre_live_runbook(
        db,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    runbook_payload = AutopilotPreLiveRunbookOut.model_validate(runbook).model_dump(mode="json")
    payload = build_release_candidate_snapshot_payload(runbook_payload)
    snapshot = AutopilotPreLiveReleaseCandidateSnapshot(
        snapshot_key=str(payload["snapshot_key"]),
        status=str(payload["status"]),
        ready_for_go_review=bool(payload["ready_for_go_review"]),
        activation_request_id=payload.get("activation_request_id"),
        outreach_run_id=payload.get("outreach_run_id"),
        vehicle_request_id=payload.get("vehicle_request_id"),
        runbook_generated_at=runbook.get("generated_at"),
        snapshot_payload_json=payload["snapshot_payload_json"],
        provider_registry_json=payload["provider_registry_json"],
        approval_evidence_summary_json=payload["approval_evidence_summary_json"],
        ci_eval_gate_summary_json=payload["ci_eval_gate_summary_json"],
        final_readiness_snapshot_json=payload["final_readiness_snapshot_json"],
        noop_rehearsal_snapshot_json=payload["noop_rehearsal_snapshot_json"],
        no_outbound_proof_json=payload["no_outbound_proof_json"],
        launch_eligibility_snapshot_json=payload["launch_eligibility_snapshot_json"],
        blockers_json=payload["blockers_json"],
        warnings_json=payload["warnings_json"],
        fingerprint=str(payload["fingerprint"]),
        read_only=True,
        immutable=True,
        live_outbound_enabled=bool(payload["live_outbound_enabled"]),
        external_provider_called=bool(payload["external_provider_called"]),
        outbound_record_created=bool(payload["outbound_record_created"]),
        outreach_triggered=bool(payload["outreach_triggered"]),
        forbidden_side_effects_confirmed=bool(payload["forbidden_side_effects_confirmed"]),
        created_by_operator_id=operator_user_id,
        created_at=utc_now(),
    )
    db.add(snapshot)
    await db.flush()
    return serialize_pre_live_release_candidate_snapshot(snapshot)


async def list_pre_live_release_candidate_snapshots(
    db: AsyncSession,
    *,
    activation_id: int | None = None,
    outreach_run_id: int | None = None,
) -> list[dict[str, Any]]:
    query = select(AutopilotPreLiveReleaseCandidateSnapshot)
    if activation_id is not None:
        query = query.where(AutopilotPreLiveReleaseCandidateSnapshot.activation_request_id == activation_id)
    if outreach_run_id is not None:
        query = query.where(AutopilotPreLiveReleaseCandidateSnapshot.outreach_run_id == outreach_run_id)
    result = await db.execute(
        query.order_by(
            AutopilotPreLiveReleaseCandidateSnapshot.created_at.desc(),
            AutopilotPreLiveReleaseCandidateSnapshot.id.desc(),
        )
    )
    return [serialize_pre_live_release_candidate_snapshot(snapshot) for snapshot in result.scalars().all()]
