from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationRequest,
    AutopilotExecutionProviderApprovalEvidence,
    AutopilotLaunchEligibilityRule,
    AutopilotNoopExecutionReport,
    AutopilotOutreachRun,
)
from services.orchestrator.autopilot_execution_readiness import evaluate_autopilot_final_outreach_readiness
from services.orchestrator.autopilot_noop_execution import latest_autopilot_noop_execution_report_for_run
from services.orchestrator.execution_provider import (
    EXECUTION_PROVIDER_CONTRACT_VERSION,
    EXECUTION_PROVIDER_NOOP,
    list_execution_provider_capabilities,
)
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ACCEPTED_STATUSES,
    EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
    EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
    EXECUTION_PROVIDER_MANIFEST_VERSION,
    list_execution_provider_approval_packets,
    list_execution_provider_approval_validations,
)


PASS_STATUSES = {"pass", "ready", "go_review_ready", "noop_only", "blocked_by_default"}
WARNING_STATUSES = {"warning"}
LIVE_LAUNCH_CHANNELS = ("email", "webform", "sms", "voice", "live_chat", "contact_discovery")
EXPECTED_CI_GATES = (
    ("backend_tests", "python -m pytest -q"),
    ("quote_parser_eval", "python -m services.evaluation.quote_parser"),
    ("closing_audit_eval", "python -m services.evaluation.closing_audit"),
    ("autopilot_noop_eval", "python -m services.evaluation.autopilot_noop_simulation"),
    ("autopilot_api_noop_eval", "python -m services.evaluation.autopilot_api_noop_simulation"),
    ("web_lint", "pnpm --dir apps/web lint"),
    ("web_build", "pnpm --dir apps/web build"),
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _json_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _item(
    key: str,
    label: str,
    status: str,
    summary: str,
    *,
    blocking: bool | None = None,
    details: dict[str, Any] | None = None,
    source_entity_type: str | None = None,
    source_entity_id: int | str | None = None,
) -> dict[str, Any]:
    normalized_status = str(status)
    if blocking is None:
        blocking = normalized_status not in PASS_STATUSES and normalized_status not in WARNING_STATUSES
    return {
        "key": key,
        "label": label,
        "status": normalized_status,
        "blocking": bool(blocking),
        "summary": summary,
        "source_entity_type": source_entity_type,
        "source_entity_id": source_entity_id,
        "details": details or {},
    }


def _section(key: str, label: str, items: list[dict[str, Any]], summary: str | None = None) -> dict[str, Any]:
    blocking = any(bool(item.get("blocking")) for item in items)
    has_warning = any(item.get("status") == "warning" for item in items)
    status = "blocked" if blocking else "warning" if has_warning else "pass"
    return {
        "key": key,
        "label": label,
        "status": status,
        "passed": not blocking,
        "blocking": blocking,
        "summary": summary or _section_summary(label, status),
        "items": items,
    }


def _section_summary(label: str, status: str) -> str:
    if status == "pass":
        return f"{label} passed."
    if status == "warning":
        return f"{label} has non-blocking warnings."
    return f"{label} has blocking items."


def _side_effects_all_zero(value: Any) -> bool:
    payload = _json_dict(value)
    if payload.get("all_zero") is True:
        return True
    delta = payload.get("delta")
    return isinstance(delta, dict) and all(int(count or 0) == 0 for count in delta.values())


def _serialize_evidence(record: AutopilotExecutionProviderApprovalEvidence) -> dict[str, Any]:
    return {
        "id": record.id,
        "provider_name": record.provider_name,
        "checklist_key": record.checklist_key,
        "status": record.status,
        "note": record.note,
        "source_ref": record.source_ref,
        "reviewer": record.reviewer,
        "reviewer_operator_id": record.reviewer_operator_id,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


async def _load_evidence_records(db: AsyncSession) -> list[dict[str, Any]]:
    result = await db.execute(
        select(AutopilotExecutionProviderApprovalEvidence).order_by(
            AutopilotExecutionProviderApprovalEvidence.provider_name.asc(),
            AutopilotExecutionProviderApprovalEvidence.checklist_key.asc(),
            AutopilotExecutionProviderApprovalEvidence.created_at.desc(),
            AutopilotExecutionProviderApprovalEvidence.id.desc(),
        )
    )
    return [_serialize_evidence(record) for record in result.scalars().all()]


async def _load_active_launch_rules(db: AsyncSession) -> list[AutopilotLaunchEligibilityRule]:
    result = await db.execute(
        select(AutopilotLaunchEligibilityRule)
        .where(AutopilotLaunchEligibilityRule.active.is_(True))
        .order_by(
            AutopilotLaunchEligibilityRule.channel.asc(),
            AutopilotLaunchEligibilityRule.state_code.asc(),
            AutopilotLaunchEligibilityRule.id.asc(),
        )
    )
    return list(result.scalars().all())


async def _selected_context(
    db: AsyncSession,
    *,
    activation_id: int | None = None,
    outreach_run_id: int | None = None,
) -> tuple[AutopilotActivationRequest | None, AutopilotOutreachRun | None]:
    if outreach_run_id is not None:
        run = await db.get(AutopilotOutreachRun, outreach_run_id)
        activation = await db.get(AutopilotActivationRequest, run.activation_request_id) if run is not None else None
        return activation, run

    activation: AutopilotActivationRequest | None = None
    if activation_id is not None:
        activation = await db.get(AutopilotActivationRequest, activation_id)

    query = select(AutopilotOutreachRun)
    if activation_id is not None:
        query = query.where(AutopilotOutreachRun.activation_request_id == activation_id)
    result = await db.execute(
        query.order_by(AutopilotOutreachRun.created_at.desc(), AutopilotOutreachRun.id.desc()).limit(1)
    )
    run = result.scalar_one_or_none()
    if activation is None and run is not None:
        activation = await db.get(AutopilotActivationRequest, run.activation_request_id)
    return activation, run


def _provider_registry_section() -> dict[str, Any]:
    providers = list_execution_provider_capabilities()
    registered_names = [str(provider.get("name")) for provider in providers]
    live_enabled = any(bool(provider.get("live_outbound_enabled")) for provider in providers)
    external_enabled = any(bool(provider.get("external_provider_enabled")) for provider in providers)
    creates_records = any(bool(provider.get("creates_outbound_records")) for provider in providers)
    noop_only = registered_names == [EXECUTION_PROVIDER_NOOP] and not live_enabled and not external_enabled and not creates_records

    return _section(
        "execution_provider_registry",
        "Execution Provider Registry",
        [
            _item(
                "noop_only_registered",
                "No-op provider only",
                "pass" if noop_only else "blocked",
                "Only the no-op rehearsal provider is registered."
                if noop_only
                else "A live or unexpected execution provider is registered or enabled.",
                details={
                    "contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
                    "registered_provider_names": registered_names,
                    "providers": providers,
                    "live_outbound_enabled": live_enabled,
                    "external_provider_enabled": external_enabled,
                    "creates_outbound_records": creates_records,
                },
            ),
            _item(
                "provider_registry_non_executing",
                "Provider registry is non-executing",
                "pass" if not live_enabled and not external_enabled and not creates_records else "blocked",
                "Registered provider capabilities cannot call external providers or create outbound records."
                if not live_enabled and not external_enabled and not creates_records
                else "Provider capabilities advertise live outbound, external provider, or outbound record creation.",
                details={
                    "live_outbound_enabled": live_enabled,
                    "external_provider_enabled": external_enabled,
                    "creates_outbound_records": creates_records,
                },
            ),
        ],
        "Execution provider registry confirms no-op-only behavior.",
    )


def _live_provider_section() -> dict[str, Any]:
    packets = list_execution_provider_approval_packets()
    approved_names = [
        str(packet.get("provider_name"))
        for packet in packets
        if packet.get("approval_status") == EXECUTION_PROVIDER_APPROVAL_APPROVED
    ]
    blocked_names = [
        str(packet.get("provider_name"))
        for packet in packets
        if packet.get("approval_status") != EXECUTION_PROVIDER_APPROVAL_APPROVED
    ]
    live_flags = {
        "live_outbound_enabled": any(bool(packet.get("live_outbound_enabled")) for packet in packets),
        "external_provider_enabled": any(bool(packet.get("external_provider_enabled")) for packet in packets),
        "creates_outbound_records": any(bool(packet.get("creates_outbound_records")) for packet in packets),
    }
    live_providers_blocked = not approved_names and not any(live_flags.values())

    return _section(
        "live_provider_approvals",
        "Live Provider Approvals",
        [
            _item(
                "all_live_providers_blocked",
                "Live providers remain blocked",
                "pass" if live_providers_blocked else "blocked",
                "All live provider approval packets remain blocked pending later review."
                if live_providers_blocked
                else "At least one live provider appears approved or live-enabled.",
                details={
                    "packet_version": EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
                    "manifest_version": EXECUTION_PROVIDER_MANIFEST_VERSION,
                    "approved_provider_names": approved_names,
                    "blocked_provider_names": blocked_names,
                    "packet_count": len(packets),
                    **live_flags,
                },
            )
        ],
        "Live execution providers are not approved for registration.",
    )


async def _approval_evidence_section(db: AsyncSession) -> dict[str, Any]:
    evidence_records = await _load_evidence_records(db)
    validations = list_execution_provider_approval_validations(evidence_records)
    accepted_count = sum(
        1
        for evidence in evidence_records
        if str(evidence.get("status") or "").lower() in EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ACCEPTED_STATUSES
    )
    approved_names = [
        str(validation.get("provider_name"))
        for validation in validations
        if validation.get("approved_for_registration") is True
    ]
    unsafe_flags = {
        "live_outbound_enabled": any(bool(validation.get("live_outbound_enabled")) for validation in validations),
        "external_provider_enabled": any(bool(validation.get("external_provider_enabled")) for validation in validations),
        "creates_outbound_records": any(bool(validation.get("creates_outbound_records")) for validation in validations),
        "external_provider_called": any(bool(validation.get("external_provider_called")) for validation in validations),
        "outbound_record_created": any(bool(validation.get("outbound_record_created")) for validation in validations),
    }
    evidence_summary = [
        {
            "provider_name": validation.get("provider_name"),
            "evidence_score": validation.get("evidence_score"),
            "evidence_score_max": validation.get("evidence_score_max"),
            "missing_required_count": validation.get("missing_required_count"),
            "ready_for_approval_review": validation.get("ready_for_approval_review"),
            "approved_for_registration": validation.get("approved_for_registration"),
        }
        for validation in validations
    ]

    return _section(
        "provider_approval_evidence",
        "Provider Approval Evidence",
        [
            _item(
                "evidence_records_readable",
                "Evidence records readable",
                "pass" if evidence_records else "warning",
                "Provider approval evidence records are available for review."
                if evidence_records
                else "No provider approval evidence records are present yet; live providers still remain blocked.",
                blocking=False,
                details={
                    "record_count": len(evidence_records),
                    "accepted_count": accepted_count,
                    "validation_version": EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
                    "validations": evidence_summary,
                },
            ),
            _item(
                "evidence_does_not_approve_provider",
                "Evidence does not approve live providers",
                "pass" if not approved_names and not any(unsafe_flags.values()) else "blocked",
                "Evidence scoring has not approved live provider registration or caused outbound side effects."
                if not approved_names and not any(unsafe_flags.values())
                else "Evidence validation indicates a live provider approval or outbound side effect.",
                details={
                    "approved_provider_names": approved_names,
                    **unsafe_flags,
                },
            ),
        ],
        "Provider evidence is visible without enabling live delivery.",
    )


def _evaluation_gates_section() -> dict[str, Any]:
    workflow_path = _repo_root() / ".github" / "workflows" / "ci.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8") if workflow_path.exists() else ""
    items = [
        _item(
            key,
            key.replace("_", " ").title(),
            "pass" if expected in workflow_text else "blocked",
            f"CI includes `{expected}`." if expected in workflow_text else f"CI is missing `{expected}`.",
            details={"workflow_path": str(workflow_path), "expected_command": expected},
        )
        for key, expected in EXPECTED_CI_GATES
    ]
    items.insert(
        0,
        _item(
            "ci_workflow_present",
            "CI workflow present",
            "pass" if workflow_path.exists() else "blocked",
            "CI workflow file is present." if workflow_path.exists() else "CI workflow file is missing.",
            details={"workflow_path": str(workflow_path)},
        ),
    )
    return _section("evaluation_gates", "Evaluation Gates", items, "CI declares backend, web, and evaluation gates.")


async def _launch_eligibility_section(db: AsyncSession) -> dict[str, Any]:
    rules = await _load_active_launch_rules(db)
    draft_rules = [rule for rule in rules if rule.channel == "email_draft_review" and rule.status == "eligible"]
    eligible_live_rules = [
        {
            "id": rule.id,
            "state_code": rule.state_code,
            "channel": rule.channel,
            "status": rule.status,
            "disclosure_version": rule.disclosure_version,
        }
        for rule in rules
        if rule.channel in LIVE_LAUNCH_CHANNELS and rule.status == "eligible"
    ]
    live_status_by_channel = {
        channel: sorted(
            {rule.status for rule in rules if rule.channel == channel}
        )
        or ["blocked_by_default"]
        for channel in LIVE_LAUNCH_CHANNELS
    }

    return _section(
        "launch_eligibility",
        "Launch Eligibility",
        [
            _item(
                "email_draft_review_eligible",
                "Email draft review eligible",
                "pass" if draft_rules else "blocked",
                "Email draft review has an active eligible rule."
                if draft_rules
                else "Email draft review does not have an active eligible launch rule.",
                details={"matching_rule_ids": [rule.id for rule in draft_rules]},
            ),
            _item(
                "live_channels_not_eligible",
                "Live channels are not eligible",
                "pass" if not eligible_live_rules else "blocked",
                "Live channels are review-required, blocked, unknown, or absent by default."
                if not eligible_live_rules
                else "At least one live channel has an active eligible launch rule.",
                details={
                    "eligible_live_rules": eligible_live_rules,
                    "live_status_by_channel": live_status_by_channel,
                },
            ),
        ],
        "Launch eligibility allows draft review only and keeps live channels gated.",
    )


async def _final_readiness_section(
    db: AsyncSession,
    run: AutopilotOutreachRun | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if run is None:
        return (
            _section(
                "final_readiness",
                "Final Readiness",
                [
                    _item(
                        "staged_run_present",
                        "Staged run present",
                        "missing",
                        "No staged Autopilot outreach run was found for this runbook.",
                    )
                ],
                "No staged run is available for final readiness review.",
            ),
            None,
        )

    readiness = await evaluate_autopilot_final_outreach_readiness(db, outreach_run_id=run.id)
    if readiness is None:
        return (
            _section(
                "final_readiness",
                "Final Readiness",
                [
                    _item(
                        "final_readiness_available",
                        "Final readiness available",
                        "missing",
                        "Final readiness payload could not be generated for this staged run.",
                        source_entity_type="autopilot_outreach_run",
                        source_entity_id=run.id,
                    )
                ],
                "Final readiness could not be generated.",
            ),
            None,
        )

    return (
        _section(
            "final_readiness",
            "Final Readiness",
            [
                _item(
                    "final_readiness_ready",
                    "Final readiness ready",
                    "pass" if readiness.get("ready") is True else str(readiness.get("status") or "blocked"),
                    "Final outreach readiness is ready for future execution review."
                    if readiness.get("ready") is True
                    else "Final outreach readiness is not ready for go/no-go review.",
                    details={
                        "status": readiness.get("status"),
                        "blocking_reasons": readiness.get("blocking_reasons") or [],
                        "warnings": readiness.get("warnings") or [],
                        "checklist": readiness.get("checklist") or [],
                        "recommended_next_action": readiness.get("recommended_next_action"),
                    },
                    source_entity_type="autopilot_outreach_run",
                    source_entity_id=run.id,
                )
            ],
            "Final readiness summarizes policy, authorization, launch, and buyer-review gates.",
        ),
        readiness,
    )


def _buyer_approval_section(readiness: dict[str, Any] | None) -> dict[str, Any]:
    checklist = {
        str(item.get("key")): item
        for item in (readiness or {}).get("checklist", [])
        if isinstance(item, dict)
    }
    approval_keys = (
        ("buyer_outreach_authorization_approved", "Buyer outreach authorization"),
        ("buyer_target_set_review_approved", "Buyer dealer-target review"),
        ("buyer_target_envelope_review_approved", "Buyer message-preview review"),
    )
    items: list[dict[str, Any]] = []
    for key, label in approval_keys:
        source = checklist.get(key)
        if source is None:
            items.append(_item(key, label, "missing", f"{label} was not found in final readiness."))
            continue
        items.append(
            _item(
                key,
                label,
                "pass" if source.get("status") == "pass" else str(source.get("status") or "blocked"),
                str(source.get("summary") or f"{label} is not approved."),
                source_entity_type=source.get("source_entity_type"),
                source_entity_id=source.get("source_entity_id"),
                details={"source_check": source},
            )
        )

    return _section(
        "buyer_approval_gates",
        "Buyer Approval Gates",
        items,
        "Buyer approvals are checked from durable approval-gate state, not OIDC claims.",
    )


async def _no_outbound_section(
    db: AsyncSession,
    run: AutopilotOutreachRun | None,
    readiness: dict[str, Any] | None,
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    readiness_side_effects = _json_dict((readiness or {}).get("side_effect_counts"))
    readiness_zero = (
        readiness is not None
        and readiness.get("outreach_triggered") is False
        and readiness.get("forbidden_side_effects_confirmed") is True
        and _side_effects_all_zero(readiness_side_effects)
    )
    items.append(
        _item(
            "final_readiness_no_outbound",
            "Final readiness no-outbound proof",
            "pass" if readiness_zero else "blocked",
            "Final readiness evaluation created no forbidden outbound/channel records."
            if readiness_zero
            else "Final readiness no-outbound proof is missing or not zero.",
            details={
                "outreach_triggered": (readiness or {}).get("outreach_triggered"),
                "forbidden_side_effects_confirmed": (readiness or {}).get("forbidden_side_effects_confirmed"),
                "side_effect_counts": readiness_side_effects,
            },
            source_entity_type="autopilot_outreach_run" if run is not None else None,
            source_entity_id=run.id if run is not None else None,
        )
    )

    report: AutopilotNoopExecutionReport | None = None
    if run is not None:
        report = await latest_autopilot_noop_execution_report_for_run(db, outreach_run_id=run.id)
    report_side_effects = _json_dict(report.side_effect_counts_json if report is not None else None)
    report_zero = (
        report is not None
        and report.status == "completed"
        and bool(report.forbidden_side_effects_confirmed)
        and _side_effects_all_zero(report_side_effects)
    )
    items.append(
        _item(
            "noop_execution_report_completed",
            "No-op rehearsal completed",
            "pass" if report_zero else "missing" if report is None else "blocked",
            "Latest no-op rehearsal completed with zero forbidden side effects."
            if report_zero
            else "A completed no-op execution rehearsal with zero side effects is required before go/no-go review.",
            details={
                "report_id": report.id if report is not None else None,
                "status": report.status if report is not None else None,
                "adapter_name": report.adapter_name if report is not None else None,
                "target_count": report.target_count if report is not None else None,
                "simulated_success_count": report.simulated_success_count if report is not None else None,
                "side_effect_counts": report_side_effects,
                "forbidden_side_effects_confirmed": report.forbidden_side_effects_confirmed if report is not None else None,
            },
            source_entity_type="autopilot_noop_execution_report" if report is not None else None,
            source_entity_id=report.id if report is not None else None,
        )
    )

    return _section(
        "no_outbound_proof",
        "No-Outbound Proof",
        items,
        "Readiness and no-op rehearsal prove no dealer contact or outbound records were created.",
    )


def _collect_blockers(sections: list[dict[str, Any]]) -> list[str]:
    blockers: list[str] = []
    for section in sections:
        for item in section.get("items", []):
            if item.get("blocking"):
                blockers.append(f"{section.get('label')}: {item.get('summary')}")
    return blockers


def _collect_warnings(sections: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    for section in sections:
        for item in section.get("items", []):
            if item.get("status") == "warning":
                warnings.append(f"{section.get('label')}: {item.get('summary')}")
    return warnings


async def build_autopilot_pre_live_runbook(
    db: AsyncSession,
    *,
    activation_id: int | None = None,
    outreach_run_id: int | None = None,
) -> dict[str, Any]:
    activation, run = await _selected_context(db, activation_id=activation_id, outreach_run_id=outreach_run_id)
    final_readiness_section, final_readiness = await _final_readiness_section(db, run)
    sections = [
        _provider_registry_section(),
        _live_provider_section(),
        await _approval_evidence_section(db),
        _evaluation_gates_section(),
        await _launch_eligibility_section(db),
        final_readiness_section,
        _buyer_approval_section(final_readiness),
        await _no_outbound_section(db, run, final_readiness),
    ]
    blockers = _collect_blockers(sections)
    warnings = _collect_warnings(sections)
    ready = not blockers
    status = "go_review_ready" if ready else "blocked"
    activation_id_out = activation.id if activation is not None else run.activation_request_id if run is not None else None
    vehicle_request_id = (
        activation.vehicle_request_id
        if activation is not None
        else run.vehicle_request_id if run is not None else None
    )

    return {
        "generated_at": utc_now(),
        "status": status,
        "ready_for_go_review": ready,
        "read_only": True,
        "non_executing": True,
        "activation_request_id": activation_id_out,
        "staged_run_id": run.id if run is not None else None,
        "vehicle_request_id": vehicle_request_id,
        "sections": sections,
        "blockers": blockers,
        "warnings": warnings,
        "recommended_next_action": (
            "Pre-live checks are green for operator go/no-go review. Keep production delivery disabled until a separate approved launch step."
            if ready
            else blockers[0] if blockers else "Review warnings before go/no-go."
        ),
        "live_outbound_enabled": False,
        "external_provider_enabled": False,
        "creates_outbound_records": False,
        "external_provider_called": False,
        "outbound_record_created": False,
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": True,
        "summary": {
            "section_count": len(sections),
            "blocking_section_keys": [section["key"] for section in sections if section["blocking"]],
            "warning_count": len(warnings),
            "provider_contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
            "manifest_version": EXECUTION_PROVIDER_MANIFEST_VERSION,
            "packet_version": EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
            "validation_version": EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
            "selected_by": "outreach_run_id" if outreach_run_id is not None else "activation_id" if activation_id is not None else "latest",
        },
    }
