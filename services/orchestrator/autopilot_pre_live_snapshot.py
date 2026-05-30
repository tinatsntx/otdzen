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
DRIFT_CHECK_VERSION = "autopilot-pre-live-rc-snapshot-drift-v1"
VOLATILE_COMPARISON_KEYS = {
    "created_at",
    "updated_at",
    "generated_at",
    "runbook_generated_at",
    "checked_at",
    "prepared_at",
    "reviewed_at",
}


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


def _stable_compare_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _stable_compare_value(child)
            for key, child in sorted(value.items(), key=lambda item: str(item[0]))
            if str(key) not in VOLATILE_COMPARISON_KEYS and not str(key).endswith("_at")
        }
    if isinstance(value, list):
        return [_stable_compare_value(child) for child in value]
    return value


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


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


def _state_fingerprint_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return _stable_compare_value(_fingerprint_payload(payload))


def _state_fingerprint(payload: dict[str, Any]) -> str:
    return _sha256_json(_state_fingerprint_payload(payload))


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


async def latest_pre_live_release_candidate_snapshot(
    db: AsyncSession,
    *,
    activation_id: int | None = None,
    outreach_run_id: int | None = None,
) -> AutopilotPreLiveReleaseCandidateSnapshot | None:
    query = select(AutopilotPreLiveReleaseCandidateSnapshot)
    if activation_id is not None:
        query = query.where(AutopilotPreLiveReleaseCandidateSnapshot.activation_request_id == activation_id)
    if outreach_run_id is not None:
        query = query.where(AutopilotPreLiveReleaseCandidateSnapshot.outreach_run_id == outreach_run_id)
    result = await db.execute(
        query.order_by(
            AutopilotPreLiveReleaseCandidateSnapshot.created_at.desc(),
            AutopilotPreLiveReleaseCandidateSnapshot.id.desc(),
        ).limit(1)
    )
    return result.scalar_one_or_none()


def _drift_item(
    key: str,
    label: str,
    *,
    status: str,
    summary: str,
    severity: str = "info",
    snapshot_value: Any = None,
    current_value: Any = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": status,
        "severity": severity,
        "changed": status in {"changed", "stale", "blocked"},
        "summary": summary,
        "snapshot_value": snapshot_value,
        "current_value": current_value,
    }


def _comparison_status(snapshot_value: Any, current_value: Any) -> str:
    return "unchanged" if _stable_compare_value(snapshot_value) == _stable_compare_value(current_value) else "changed"


def _comparison_item(
    key: str,
    label: str,
    *,
    snapshot_value: Any,
    current_value: Any,
    changed_summary: str,
    unchanged_summary: str,
    severity: str = "warning",
) -> dict[str, Any]:
    status = _comparison_status(snapshot_value, current_value)
    return _drift_item(
        key,
        label,
        status=status,
        severity="info" if status == "unchanged" else severity,
        summary=unchanged_summary if status == "unchanged" else changed_summary,
        snapshot_value=snapshot_value,
        current_value=current_value,
    )


def _snapshot_comparison_payload(snapshot: AutopilotPreLiveReleaseCandidateSnapshot) -> dict[str, Any]:
    payload = _json_dict(snapshot.snapshot_payload_json)
    return {
        "status": snapshot.status,
        "ready_for_go_review": bool(snapshot.ready_for_go_review),
        "activation_request_id": snapshot.activation_request_id,
        "staged_run_id": snapshot.outreach_run_id,
        "vehicle_request_id": snapshot.vehicle_request_id,
        "snapshot_payload_json": payload,
        "provider_registry_json": snapshot.provider_registry_json or {},
        "approval_evidence_summary_json": snapshot.approval_evidence_summary_json or {},
        "ci_eval_gate_summary_json": snapshot.ci_eval_gate_summary_json or {},
        "final_readiness_snapshot_json": snapshot.final_readiness_snapshot_json or {},
        "noop_rehearsal_snapshot_json": snapshot.noop_rehearsal_snapshot_json or {},
        "no_outbound_proof_json": snapshot.no_outbound_proof_json or {},
        "launch_eligibility_snapshot_json": snapshot.launch_eligibility_snapshot_json or {},
        "blockers_json": snapshot.blockers_json or [],
        "warnings_json": snapshot.warnings_json or [],
        "state_fingerprint": _state_fingerprint(payload) if payload else None,
    }


def _current_comparison_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": payload.get("status"),
        "ready_for_go_review": bool(payload.get("ready_for_go_review")),
        "activation_request_id": payload.get("activation_request_id"),
        "staged_run_id": payload.get("outreach_run_id"),
        "vehicle_request_id": payload.get("vehicle_request_id"),
        "snapshot_payload_json": payload.get("snapshot_payload_json") or {},
        "provider_registry_json": payload.get("provider_registry_json") or {},
        "approval_evidence_summary_json": payload.get("approval_evidence_summary_json") or {},
        "ci_eval_gate_summary_json": payload.get("ci_eval_gate_summary_json") or {},
        "final_readiness_snapshot_json": payload.get("final_readiness_snapshot_json") or {},
        "noop_rehearsal_snapshot_json": payload.get("noop_rehearsal_snapshot_json") or {},
        "no_outbound_proof_json": payload.get("no_outbound_proof_json") or {},
        "launch_eligibility_snapshot_json": payload.get("launch_eligibility_snapshot_json") or {},
        "blockers_json": payload.get("blockers_json") or [],
        "warnings_json": payload.get("warnings_json") or [],
        "state_fingerprint": _state_fingerprint(payload.get("snapshot_payload_json") or {}),
    }


async def build_pre_live_release_candidate_snapshot_drift(
    db: AsyncSession,
    *,
    snapshot_id: int | None = None,
    activation_id: int | None = None,
    outreach_run_id: int | None = None,
) -> dict[str, Any]:
    snapshot: AutopilotPreLiveReleaseCandidateSnapshot | None
    if snapshot_id is not None:
        snapshot = await db.get(AutopilotPreLiveReleaseCandidateSnapshot, snapshot_id)
        if snapshot is None:
            return {
                "drift_check_version": DRIFT_CHECK_VERSION,
                "status": "stale",
                "drift_detected": True,
                "snapshot_id": snapshot_id,
                "snapshot_key": None,
                "snapshot_fingerprint": None,
                "current_fingerprint": None,
                "snapshot_state_fingerprint": None,
                "current_state_fingerprint": None,
                "state_fingerprint_match": False,
                "snapshot_created_at": None,
                "snapshot_runbook_generated_at": None,
                "current_runbook_generated_at": None,
                "activation_request_id": activation_id,
                "outreach_run_id": outreach_run_id,
                "staged_run_id": outreach_run_id,
                "vehicle_request_id": None,
                "items": [
                    _drift_item(
                        "snapshot_present",
                        "Snapshot present",
                        status="stale",
                        severity="warning",
                        summary="The requested release-candidate snapshot does not exist.",
                    )
                ],
                "blockers": ["Requested release-candidate snapshot was not found."],
                "warnings": [],
                "recommended_next_action": "Create a new release-candidate snapshot after the current runbook is ready.",
                "read_only": True,
                "non_executing": True,
                "live_outbound_enabled": False,
                "external_provider_called": False,
                "outbound_record_created": False,
                "outreach_triggered": False,
                "forbidden_side_effects_confirmed": True,
            }
        activation_id = snapshot.activation_request_id
        outreach_run_id = snapshot.outreach_run_id
    else:
        snapshot = await latest_pre_live_release_candidate_snapshot(
            db,
            activation_id=activation_id,
            outreach_run_id=outreach_run_id,
        )

    runbook = await build_autopilot_pre_live_runbook(
        db,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    runbook_payload = AutopilotPreLiveRunbookOut.model_validate(runbook).model_dump(mode="json")
    current_payload = build_release_candidate_snapshot_payload(runbook_payload)
    current_comparison = _current_comparison_payload(current_payload)

    if snapshot is None:
        return {
            "drift_check_version": DRIFT_CHECK_VERSION,
            "status": "stale",
            "drift_detected": True,
            "snapshot_id": None,
            "snapshot_key": None,
            "snapshot_fingerprint": None,
            "current_fingerprint": current_payload["fingerprint"],
            "snapshot_state_fingerprint": None,
            "current_state_fingerprint": current_comparison["state_fingerprint"],
            "state_fingerprint_match": False,
            "snapshot_created_at": None,
            "snapshot_runbook_generated_at": None,
            "current_runbook_generated_at": current_payload.get("runbook_generated_at"),
            "activation_request_id": current_comparison["activation_request_id"],
            "outreach_run_id": current_comparison["staged_run_id"],
            "staged_run_id": current_comparison["staged_run_id"],
            "vehicle_request_id": current_comparison["vehicle_request_id"],
            "items": [
                _drift_item(
                    "snapshot_present",
                    "Snapshot present",
                    status="stale",
                    severity="warning",
                    summary="No release-candidate snapshot exists for this selected context.",
                    current_value={"current_status": current_payload["status"]},
                )
            ],
            "blockers": ["No release-candidate snapshot exists for this selected context."],
            "warnings": current_payload.get("warnings_json") or [],
            "recommended_next_action": "Create a release-candidate snapshot after the current runbook is ready.",
            "read_only": True,
            "non_executing": True,
            "live_outbound_enabled": False,
            "external_provider_called": False,
            "outbound_record_created": False,
            "outreach_triggered": False,
            "forbidden_side_effects_confirmed": True,
        }

    snapshot_comparison = _snapshot_comparison_payload(snapshot)
    state_fingerprint_match = (
        snapshot_comparison["state_fingerprint"] is not None
        and snapshot_comparison["state_fingerprint"] == current_comparison["state_fingerprint"]
    )
    exact_fingerprint_match = snapshot.fingerprint == current_payload["fingerprint"]
    items = [
        _drift_item(
            "snapshot_fingerprint",
            "Timestamped snapshot fingerprint",
            status="unchanged" if exact_fingerprint_match else "changed",
            severity="info",
            summary="Timestamped fingerprint matches the freshly generated runbook."
            if exact_fingerprint_match
            else "Timestamped fingerprint differs; use stable state fingerprint to decide evidence drift.",
            snapshot_value=snapshot.fingerprint,
            current_value=current_payload["fingerprint"],
        ),
        _drift_item(
            "state_fingerprint",
            "Stable state fingerprint",
            status="unchanged" if state_fingerprint_match else "changed",
            severity="warning" if not state_fingerprint_match else "info",
            summary="Snapshot evidence matches the current runbook state."
            if state_fingerprint_match
            else "Snapshot evidence differs from the current runbook state.",
            snapshot_value=snapshot_comparison["state_fingerprint"],
            current_value=current_comparison["state_fingerprint"],
        ),
        _comparison_item(
            "runbook_verdict",
            "Runbook verdict",
            snapshot_value={
                "status": snapshot_comparison["status"],
                "ready_for_go_review": snapshot_comparison["ready_for_go_review"],
            },
            current_value={
                "status": current_comparison["status"],
                "ready_for_go_review": current_comparison["ready_for_go_review"],
            },
            changed_summary="Runbook go/no-go verdict changed since the snapshot.",
            unchanged_summary="Runbook go/no-go verdict is unchanged.",
        ),
        _comparison_item(
            "provider_registry",
            "Provider registry",
            snapshot_value=snapshot_comparison["provider_registry_json"],
            current_value=current_comparison["provider_registry_json"],
            changed_summary="Execution-provider registry evidence changed since the snapshot.",
            unchanged_summary="Execution-provider registry evidence is unchanged.",
        ),
        _comparison_item(
            "approval_evidence",
            "Approval evidence score",
            snapshot_value=snapshot_comparison["approval_evidence_summary_json"],
            current_value=current_comparison["approval_evidence_summary_json"],
            changed_summary="Live-provider approval evidence score changed since the snapshot.",
            unchanged_summary="Live-provider approval evidence score is unchanged.",
        ),
        _comparison_item(
            "ci_eval_gates",
            "CI/evaluation gates",
            snapshot_value=snapshot_comparison["ci_eval_gate_summary_json"],
            current_value=current_comparison["ci_eval_gate_summary_json"],
            changed_summary="CI/evaluation gate evidence changed since the snapshot.",
            unchanged_summary="CI/evaluation gate evidence is unchanged.",
        ),
        _comparison_item(
            "launch_eligibility",
            "Launch eligibility",
            snapshot_value=snapshot_comparison["launch_eligibility_snapshot_json"],
            current_value=current_comparison["launch_eligibility_snapshot_json"],
            changed_summary="Launch-eligibility evidence changed since the snapshot.",
            unchanged_summary="Launch-eligibility evidence is unchanged.",
        ),
        _comparison_item(
            "final_readiness",
            "Final readiness",
            snapshot_value=snapshot_comparison["final_readiness_snapshot_json"],
            current_value=current_comparison["final_readiness_snapshot_json"],
            changed_summary="Final readiness evidence changed since the snapshot.",
            unchanged_summary="Final readiness evidence is unchanged.",
        ),
        _comparison_item(
            "noop_rehearsal",
            "No-op rehearsal",
            snapshot_value=snapshot_comparison["noop_rehearsal_snapshot_json"],
            current_value=current_comparison["noop_rehearsal_snapshot_json"],
            changed_summary="No-op rehearsal evidence changed since the snapshot.",
            unchanged_summary="No-op rehearsal evidence is unchanged.",
        ),
        _comparison_item(
            "no_outbound_proof",
            "No-outbound proof",
            snapshot_value=snapshot_comparison["no_outbound_proof_json"],
            current_value=current_comparison["no_outbound_proof_json"],
            changed_summary="No-outbound proof changed since the snapshot.",
            unchanged_summary="No-outbound proof is unchanged.",
        ),
        _comparison_item(
            "blockers_warnings",
            "Blockers and warnings",
            snapshot_value={
                "blockers": snapshot_comparison["blockers_json"],
                "warnings": snapshot_comparison["warnings_json"],
            },
            current_value={
                "blockers": current_comparison["blockers_json"],
                "warnings": current_comparison["warnings_json"],
            },
            changed_summary="Runbook blockers or warnings changed since the snapshot.",
            unchanged_summary="Runbook blockers and warnings are unchanged.",
        ),
    ]

    current_blocked = current_payload["status"] != "go_review_ready" or not bool(current_payload["ready_for_go_review"])
    drift_detected = not state_fingerprint_match
    if current_blocked:
        status = "blocked"
    elif drift_detected:
        status = "changed"
    else:
        status = "unchanged"

    return {
        "drift_check_version": DRIFT_CHECK_VERSION,
        "status": status,
        "drift_detected": drift_detected or current_blocked,
        "snapshot_id": snapshot.id,
        "snapshot_key": snapshot.snapshot_key,
        "snapshot_fingerprint": snapshot.fingerprint,
        "current_fingerprint": current_payload["fingerprint"],
        "snapshot_state_fingerprint": snapshot_comparison["state_fingerprint"],
        "current_state_fingerprint": current_comparison["state_fingerprint"],
        "state_fingerprint_match": state_fingerprint_match,
        "snapshot_created_at": snapshot.created_at,
        "snapshot_runbook_generated_at": snapshot.runbook_generated_at,
        "current_runbook_generated_at": current_payload.get("runbook_generated_at"),
        "activation_request_id": current_comparison["activation_request_id"],
        "outreach_run_id": current_comparison["staged_run_id"],
        "staged_run_id": current_comparison["staged_run_id"],
        "vehicle_request_id": current_comparison["vehicle_request_id"],
        "items": items,
        "blockers": current_payload.get("blockers_json") or [],
        "warnings": current_payload.get("warnings_json") or [],
        "recommended_next_action": (
            "Current runbook is blocked; resolve blockers before relying on this release-candidate snapshot."
            if current_blocked
            else "Current runbook changed; create a fresh release-candidate snapshot before provider review."
            if drift_detected
            else "Release-candidate snapshot still matches the current runbook state."
        ),
        "read_only": True,
        "non_executing": True,
        "live_outbound_enabled": False,
        "external_provider_called": False,
        "outbound_record_created": False,
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": True,
    }
