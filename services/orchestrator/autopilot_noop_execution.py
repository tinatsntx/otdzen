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
    AutopilotNoopExecutionItem,
    AutopilotNoopExecutionReport,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    Quote,
    VehicleRequest,
)
from services.orchestrator.autopilot_envelopes import (
    ENVELOPE_PREPARED,
    latest_autopilot_target_envelope_set_for_target_set,
    load_autopilot_target_envelopes,
)
from services.orchestrator.autopilot_approval_digest import (
    AUTOPILOT_DISPATCH_APPROVAL_KIND,
)
from services.orchestrator.autopilot_execution_readiness import (
    AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND,
    READY_STATUS,
    evaluate_autopilot_final_outreach_readiness,
)
from services.orchestrator.autopilot_targeting import (
    autopilot_targeting_side_effect_counts,
    autopilot_targeting_side_effect_delta,
    latest_autopilot_dealer_target_set_for_run,
)
from services.orchestrator.execution_provider import (
    EXECUTION_PROVIDER_CONTRACT_VERSION,
    EXECUTION_PROVIDER_NOOP,
    ExecutionProviderRequest,
    execute_execution_provider,
    list_execution_provider_capabilities,
)
from services.orchestrator.sourcing import resolve_request_purchase_state
from services.policy.launch_eligibility import (
    AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    evaluate_autopilot_launch_eligibility,
)
from services.policy.middleware import policy_service


NOOP_EXECUTION_STRATEGY_VERSION = "autopilot-noop-execution-v1"
NOOP_EXECUTION_ADAPTER = EXECUTION_PROVIDER_NOOP
NOOP_REPORT_COMPLETED = "completed"
NOOP_REPORT_BLOCKED = "blocked"
NOOP_REPORT_MISSING_CONTEXT = "missing_context"
NOOP_ITEM_READY = "simulated_ready"
NOOP_ITEM_BLOCKED = "simulated_blocked"
NOOP_ITEM_MISSING_CONTEXT = "missing_context"


class AutopilotNoopExecutionError(ValueError):
    pass


class AutopilotNoopExecutionNotFound(LookupError):
    pass


def _json_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _stable_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _safe_status(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value or "")


def _policy_payload(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return value
    return {}


def _short_fingerprint(value: str | None) -> str | None:
    if not value:
        return None
    return value[:12]


def _final_readiness_signature(final_readiness: dict[str, Any]) -> str:
    checklist = [
        {
            "key": str(item.get("key") or ""),
            "status": str(item.get("status") or ""),
            "blocking": bool(item.get("blocking")),
            "source_entity_type": item.get("source_entity_type"),
            "source_entity_id": item.get("source_entity_id"),
        }
        for item in final_readiness.get("checklist", [])
        if isinstance(item, dict)
    ]
    snapshot = {
        "status": final_readiness.get("status"),
        "ready": final_readiness.get("ready"),
        "checklist": sorted(checklist, key=lambda item: item["key"]),
        "summary": _json_dict(final_readiness.get("summary")),
        "side_effect_counts": _json_dict(final_readiness.get("side_effect_counts")).get("delta", {}),
    }
    return hashlib.sha256(_stable_json(snapshot).encode("utf-8")).hexdigest()[:24]


def autopilot_noop_execution_idempotency_key(
    *,
    run: AutopilotOutreachRun,
    envelope_set: AutopilotTargetEnvelopeSet,
    final_readiness: dict[str, Any],
    envelopes: list[AutopilotTargetEnvelope],
) -> str:
    envelope_fingerprints = [
        {
            "id": envelope.id,
            "status": envelope.status,
            "template_id": envelope.template_id,
            "template_version": envelope.template_version,
            "draft_fingerprint": envelope.draft_fingerprint,
            "launch_eligibility_status": envelope.launch_eligibility_status,
            "policy_allowed": _json_dict(envelope.policy_decision_json).get("allowed"),
        }
        for envelope in envelopes
    ]
    snapshot = {
        "strategy_version": NOOP_EXECUTION_STRATEGY_VERSION,
        "outreach_run_id": run.id,
        "outreach_run_status": run.status,
        "activation_request_id": run.activation_request_id,
        "vehicle_request_id": run.vehicle_request_id,
        "envelope_set_id": envelope_set.id,
        "envelope_set_status": envelope_set.status,
        "final_readiness_status": final_readiness.get("status"),
        "final_readiness_signature": _final_readiness_signature(final_readiness),
        "envelope_fingerprints": envelope_fingerprints,
    }
    digest = hashlib.sha256(_stable_json(snapshot).encode("utf-8")).hexdigest()[:24]
    return f"autopilot-noop-execution:{run.id}:{envelope_set.id}:{digest}"


async def get_autopilot_noop_execution_report_by_key(
    db: AsyncSession,
    *,
    idempotency_key: str,
) -> AutopilotNoopExecutionReport | None:
    result = await db.execute(
        select(AutopilotNoopExecutionReport)
        .where(AutopilotNoopExecutionReport.idempotency_key == idempotency_key)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def latest_autopilot_noop_execution_report_for_run(
    db: AsyncSession,
    *,
    outreach_run_id: int,
) -> AutopilotNoopExecutionReport | None:
    result = await db.execute(
        select(AutopilotNoopExecutionReport)
        .where(AutopilotNoopExecutionReport.outreach_run_id == outreach_run_id)
        .order_by(AutopilotNoopExecutionReport.created_at.desc(), AutopilotNoopExecutionReport.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def load_autopilot_noop_execution_items(
    db: AsyncSession,
    *,
    report_id: int,
) -> list[AutopilotNoopExecutionItem]:
    result = await db.execute(
        select(AutopilotNoopExecutionItem)
        .where(AutopilotNoopExecutionItem.report_id == report_id)
        .order_by(AutopilotNoopExecutionItem.id.asc())
    )
    return list(result.scalars().all())


async def approved_autopilot_target_envelope_review_gate(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> ApprovalGate | None:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == envelope_set.buyer_id,
            ApprovalGate.vehicle_request_id == envelope_set.vehicle_request_id,
            ApprovalGate.gate_type == GateType.OUTBOUND_MESSAGE,
            ApprovalGate.status == GateStatus.APPROVED,
        )
        .order_by(ApprovalGate.decided_at.desc(), ApprovalGate.id.desc())
    )
    for gate in result.scalars().all():
        metadata = _json_dict(gate.metadata_json)
        if (
            metadata.get("kind")
            in {
                AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND,
                AUTOPILOT_DISPATCH_APPROVAL_KIND,
            }
            and int(metadata.get("envelope_set_id") or 0) == int(envelope_set.id)
            and int(metadata.get("target_set_id") or 0) == int(envelope_set.target_set_id)
        ):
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


def _noop_provider_result(
    envelope: AutopilotTargetEnvelope,
    *,
    policy_decision: dict[str, Any] | None = None,
    launch_eligibility_status: str | None = None,
) -> dict[str, Any]:
    result = execute_execution_provider(
        ExecutionProviderRequest(
            provider_name=NOOP_EXECUTION_ADAPTER,
            target_envelope_id=envelope.id,
            channel=envelope.channel,
            template_id=envelope.template_id,
            template_version=envelope.template_version,
            draft_fingerprint=envelope.draft_fingerprint,
            policy_decision=policy_decision or _json_dict(envelope.policy_decision_json),
            launch_eligibility_status=launch_eligibility_status or envelope.launch_eligibility_status,
            dealer_id=envelope.dealer_id,
            dealer_name=envelope.dealer_name,
        )
    )
    return result.to_payload()


def _blocked_readiness_reasons(final_readiness: dict[str, Any]) -> list[str]:
    reasons = [str(reason) for reason in _json_list(final_readiness.get("blocking_reasons")) if str(reason).strip()]
    if reasons:
        return reasons
    status = str(final_readiness.get("status") or "not_ready")
    return [f"Final outreach readiness is {status}."]


def _report_status(items: list[dict[str, Any]], *, final_ready: bool, side_effects_confirmed: bool) -> str:
    if not items:
        return NOOP_REPORT_MISSING_CONTEXT
    if not final_ready or not side_effects_confirmed:
        return NOOP_REPORT_BLOCKED
    if any(item["status"] == NOOP_ITEM_BLOCKED for item in items):
        return NOOP_REPORT_BLOCKED
    if any(item["status"] == NOOP_ITEM_MISSING_CONTEXT for item in items):
        return NOOP_REPORT_MISSING_CONTEXT
    return NOOP_REPORT_COMPLETED


def _item_payload_for_blocked_readiness(
    envelope: AutopilotTargetEnvelope,
    *,
    final_readiness: dict[str, Any],
) -> dict[str, Any]:
    return {
        "target_envelope_id": envelope.id,
        "dealer_id": envelope.dealer_id,
        "dealer_name": envelope.dealer_name,
        "channel": envelope.channel,
        "status": NOOP_ITEM_BLOCKED,
        "policy_decision_json": _json_dict(envelope.policy_decision_json),
        "launch_eligibility_status": envelope.launch_eligibility_status,
        "template_id": envelope.template_id,
        "template_version": envelope.template_version,
        "draft_fingerprint": envelope.draft_fingerprint,
        "simulated_provider_result_json": _noop_provider_result(envelope),
        "blocking_reasons_json": _blocked_readiness_reasons(final_readiness),
        "warnings_json": [str(warning) for warning in _json_list(final_readiness.get("warnings"))],
    }


async def _item_payload_for_envelope(
    db: AsyncSession,
    *,
    envelope: AutopilotTargetEnvelope,
    vehicle_request: VehicleRequest,
    buyer: Buyer | None,
    quote_context: dict[str, Any],
) -> dict[str, Any]:
    blocking_reasons = [str(reason) for reason in _json_list(envelope.blocking_reasons_json)]
    warnings = [str(warning) for warning in _json_list(envelope.warnings_json)]
    if envelope.status != ENVELOPE_PREPARED:
        blocking_reasons.append(f"Target envelope status is {envelope.status}.")
    if not envelope.subject_preview:
        blocking_reasons.append("Target envelope is missing a subject preview.")
    if not envelope.body_preview:
        blocking_reasons.append("Target envelope is missing a body preview.")
    if not envelope.template_id:
        blocking_reasons.append("Target envelope is missing template metadata.")
    if not envelope.template_version:
        blocking_reasons.append("Target envelope is missing template version metadata.")
    if not envelope.draft_fingerprint:
        blocking_reasons.append("Target envelope is missing a draft fingerprint.")

    policy = await policy_service.evaluate_outbound_message(
        subject=envelope.subject_preview,
        body=envelope.body_preview,
        channel=envelope.channel,
        verified_quote_available=bool(quote_context["verified_quote_available"]),
        quote_data_available=bool(quote_context["quote_data_available"]),
    )
    policy_json = {
        **_policy_payload(policy),
        "policy_checked_template_id": envelope.template_id,
        "policy_checked_template_version": envelope.template_version,
        "policy_checked_draft_fingerprint": envelope.draft_fingerprint,
        "policy_checked_at": utc_now().isoformat(),
        "noop_rehearsal": True,
        "outreach_triggered": False,
    }
    if not policy.allowed:
        blocking_reasons.append(policy.reason or "Policy middleware blocked the no-op rehearsal target.")

    purchase_state = await resolve_request_purchase_state(
        vehicle_request,
        db,
        buyer=buyer,
        buyer_loaded=buyer is not None,
    )
    launch = await evaluate_autopilot_launch_eligibility(
        db,
        state_code=purchase_state,
        channel=envelope.channel,
        disclosure_version=AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    )
    if not launch.allowed:
        blocking_reasons.append(launch.operator_message)
    elif launch.status != "eligible":
        warnings.append(launch.operator_message)

    missing_context = not envelope.template_id or not envelope.template_version or not envelope.draft_fingerprint
    status = NOOP_ITEM_MISSING_CONTEXT if missing_context else NOOP_ITEM_BLOCKED if blocking_reasons else NOOP_ITEM_READY
    return {
        "target_envelope_id": envelope.id,
        "dealer_id": envelope.dealer_id,
        "dealer_name": envelope.dealer_name,
        "channel": envelope.channel,
        "status": status,
        "policy_decision_json": policy_json,
        "launch_eligibility_status": launch.status,
        "template_id": envelope.template_id,
        "template_version": envelope.template_version,
        "draft_fingerprint": envelope.draft_fingerprint,
        "simulated_provider_result_json": _noop_provider_result(
            envelope,
            policy_decision=policy_json,
            launch_eligibility_status=launch.status,
        ),
        "blocking_reasons_json": blocking_reasons,
        "warnings_json": warnings,
    }


def noop_execution_event_payload(
    report: AutopilotNoopExecutionReport,
    items: list[AutopilotNoopExecutionItem],
) -> dict[str, Any]:
    side_effects = _json_dict(report.side_effect_counts_json)
    return {
        "buyer_id": report.buyer_id,
        "vehicle_request_id": report.vehicle_request_id,
        "activation_request_id": report.activation_request_id,
        "outreach_run_id": report.outreach_run_id,
        "envelope_set_id": report.envelope_set_id,
        "noop_execution_report_id": report.id,
        "status": report.status,
        "adapter_name": report.adapter_name,
        "target_count": int(report.target_count or 0),
        "simulated_success_count": int(report.simulated_success_count or 0),
        "simulated_blocked_count": int(report.simulated_blocked_count or 0),
        "simulated_missing_context_count": int(report.simulated_missing_context_count or 0),
        "side_effect_delta": side_effects.get("delta", {}),
        "forbidden_side_effects_confirmed": bool(report.forbidden_side_effects_confirmed),
        "template_summaries": [
            {
                "target_envelope_id": item.target_envelope_id,
                "dealer_id": item.dealer_id,
                "dealer_name": item.dealer_name,
                "channel": item.channel,
                "status": item.status,
                "template_id": item.template_id,
                "template_version": item.template_version,
                "draft_fingerprint_short": _short_fingerprint(item.draft_fingerprint),
                "launch_eligibility_status": item.launch_eligibility_status,
                "policy_allowed": bool(_json_dict(item.policy_decision_json).get("allowed")),
                "blocking_reason_count": len(_json_list(item.blocking_reasons_json)),
                "warning_count": len(_json_list(item.warnings_json)),
            }
            for item in items
        ],
        "external_provider_called": False,
        "outbound_records_created": False,
        "conversations_created": False,
        "messages_created": False,
        "emails_sent": False,
        "webforms_submitted": False,
        "sms_sent": False,
        "voice_calls_placed": False,
        "live_chat_started": False,
        "contact_discovery_started": False,
    }


async def run_autopilot_noop_execution(
    db: AsyncSession,
    *,
    outreach_run_id: int,
    created_by_operator_id: int | None,
) -> tuple[AutopilotNoopExecutionReport, bool]:
    run = await db.get(AutopilotOutreachRun, outreach_run_id)
    if run is None:
        raise AutopilotNoopExecutionNotFound("Autopilot outreach run not found")

    vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
    if vehicle_request is None:
        raise AutopilotNoopExecutionError("Vehicle request not found for staged run.")
    buyer = await db.get(Buyer, run.buyer_id)
    target_set = await latest_autopilot_dealer_target_set_for_run(db, outreach_run_id=run.id)
    if target_set is None:
        raise AutopilotNoopExecutionError("Dealer target set is required before no-op execution rehearsal.")
    envelope_set = await latest_autopilot_target_envelope_set_for_target_set(db, target_set_id=target_set.id)
    if envelope_set is None:
        raise AutopilotNoopExecutionError("Target envelope set is required before no-op execution rehearsal.")
    if (
        envelope_set.buyer_id != run.buyer_id
        or envelope_set.vehicle_request_id != run.vehicle_request_id
        or envelope_set.activation_request_id != run.activation_request_id
        or envelope_set.outreach_run_id != run.id
    ):
        raise AutopilotNoopExecutionError("Target envelope set is not aligned with the staged run.")

    envelopes = await load_autopilot_target_envelopes(db, envelope_set_id=envelope_set.id)
    before_counts = await autopilot_targeting_side_effect_counts(db)
    final_readiness = await evaluate_autopilot_final_outreach_readiness(db, outreach_run_id=run.id)
    if final_readiness is None:
        raise AutopilotNoopExecutionNotFound("Autopilot outreach run not found")

    idempotency_key = autopilot_noop_execution_idempotency_key(
        run=run,
        envelope_set=envelope_set,
        final_readiness=final_readiness,
        envelopes=envelopes,
    )
    existing = await get_autopilot_noop_execution_report_by_key(db, idempotency_key=idempotency_key)
    if existing is not None:
        return existing, False

    final_ready = final_readiness.get("status") == READY_STATUS and final_readiness.get("ready") is True
    envelope_gate = await approved_autopilot_target_envelope_review_gate(db, envelope_set=envelope_set)
    if envelope_gate is None:
        final_ready = False
        final_readiness = {
            **final_readiness,
            "blocking_reasons": [
                *_json_list(final_readiness.get("blocking_reasons")),
                "Buyer target-envelope review must be approved before no-op execution rehearsal.",
            ],
        }

    quote_context = await _quote_context(db, vehicle_request_id=vehicle_request.id)
    item_payloads: list[dict[str, Any]] = []
    if not envelopes:
        item_payloads = []
    elif not final_ready:
        item_payloads = [
            _item_payload_for_blocked_readiness(envelope, final_readiness=final_readiness)
            for envelope in envelopes
        ]
    else:
        for envelope in envelopes:
            item_payloads.append(
                await _item_payload_for_envelope(
                    db,
                    envelope=envelope,
                    vehicle_request=vehicle_request,
                    buyer=buyer,
                    quote_context=quote_context,
                )
            )

    after_counts = await autopilot_targeting_side_effect_counts(db)
    side_effect_counts = autopilot_targeting_side_effect_delta(before_counts, after_counts)
    side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    if not side_effects_confirmed:
        for payload in item_payloads:
            payload["status"] = NOOP_ITEM_BLOCKED
            payload["blocking_reasons_json"] = [
                *[str(reason) for reason in _json_list(payload.get("blocking_reasons_json"))],
                "No-op execution rehearsal changed forbidden outbound/channel table counts.",
            ]

    report = AutopilotNoopExecutionReport(
        buyer_id=run.buyer_id,
        vehicle_request_id=run.vehicle_request_id,
        activation_request_id=run.activation_request_id,
        outreach_run_id=run.id,
        envelope_set_id=envelope_set.id,
        status=_report_status(item_payloads, final_ready=final_ready, side_effects_confirmed=side_effects_confirmed),
        idempotency_key=idempotency_key,
        adapter_name=NOOP_EXECUTION_ADAPTER,
        final_readiness_snapshot_json={
            **final_readiness,
            "readiness_signature": _final_readiness_signature(final_readiness),
            "noop_strategy_version": NOOP_EXECUTION_STRATEGY_VERSION,
            "execution_provider_contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
            "registered_execution_providers": list_execution_provider_capabilities(),
        },
        target_count=len(item_payloads),
        simulated_success_count=sum(1 for payload in item_payloads if payload["status"] == NOOP_ITEM_READY),
        simulated_blocked_count=sum(1 for payload in item_payloads if payload["status"] == NOOP_ITEM_BLOCKED),
        simulated_missing_context_count=sum(1 for payload in item_payloads if payload["status"] == NOOP_ITEM_MISSING_CONTEXT),
        side_effect_counts_json=side_effect_counts,
        forbidden_side_effects_confirmed=side_effects_confirmed,
        created_by_operator_id=created_by_operator_id,
    )
    db.add(report)
    await db.flush()

    for payload in item_payloads:
        db.add(
            AutopilotNoopExecutionItem(
                report_id=report.id,
                target_envelope_id=payload["target_envelope_id"],
                dealer_id=payload["dealer_id"],
                dealer_name=payload["dealer_name"],
                channel=payload["channel"],
                status=payload["status"],
                policy_decision_json=payload["policy_decision_json"],
                launch_eligibility_status=payload["launch_eligibility_status"],
                template_id=payload["template_id"],
                template_version=payload["template_version"],
                draft_fingerprint=payload["draft_fingerprint"],
                simulated_provider_result_json=payload["simulated_provider_result_json"],
                blocking_reasons_json=payload["blocking_reasons_json"],
                warnings_json=payload["warnings_json"],
            )
        )
    await db.flush()
    return report, True
