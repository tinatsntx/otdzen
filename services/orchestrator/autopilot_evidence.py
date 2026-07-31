from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import MessageDirection
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotDispatch,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    ProductEvent,
    Quote,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from services.orchestrator.autopilot_approval_digest import (
    AUTOPILOT_DISPATCH_APPROVAL_KIND,
)


AUTOPILOT_AUTHORIZATION_KIND = "autopilot_outreach_authorization"
MAX_SAFE_TEXT_LENGTH = 280
MAX_EVENT_COUNT = 50
SENSITIVE_KEY_FRAGMENTS = (
    "raw",
    "text",
    "html",
    "email",
    "phone",
    "ssn",
    "token",
    "secret",
    "password",
    "authorization",
    "document",
    "blob",
    "payload",
    "transcript",
)
TRACKED_OUTBOUND_MODELS = {
    "Conversation": Conversation,
    "Message": Message,
    "WebformAttempt": WebformAttempt,
    "SmsBridgeState": SmsBridgeState,
    "MaskedNumberBinding": MaskedNumberBinding,
    "VoiceCallAttempt": VoiceCallAttempt,
    "ContactDiscoveryAttempt": ContactDiscoveryAttempt,
    "WebchatTranscript": WebchatTranscript,
    "EmailDeliveryEvent": EmailDeliveryEvent,
}

_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)")


@dataclass
class RedactionTracker:
    field_count: int = 0
    string_count: int = 0
    truncated_count: int = 0
    categories: set[str] = field(default_factory=set)

    def note_field(self) -> None:
        self.field_count += 1
        self.categories.add("sensitive_keys")

    def note_string(self) -> None:
        self.string_count += 1
        self.categories.add("sensitive_strings")

    def note_truncated(self) -> None:
        self.truncated_count += 1
        self.categories.add("long_text")


def enum_value(value: Any) -> str | None:
    if value is None:
        return None
    return value.value if hasattr(value, "value") else str(value)


def iso_or_none(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else None


def safe_preview(value: Any, *, limit: int = MAX_SAFE_TEXT_LENGTH, tracker: RedactionTracker | None = None) -> str:
    text = str(value or "").strip()
    text = _SSN_RE.sub("[redacted-ssn]", text)
    text = _EMAIL_RE.sub("[redacted-email]", text)
    text = _PHONE_RE.sub("[redacted-phone]", text)
    if tracker is not None and ("[redacted-" in text):
        tracker.note_string()
    if len(text) > limit:
        if tracker is not None:
            tracker.note_truncated()
        return f"{text[:limit].rstrip()}..."
    return text


def mask_email(value: str | None) -> str | None:
    text = (value or "").strip()
    if not text or "@" not in text:
        return None
    local, domain = text.split("@", 1)
    first = local[:1] or "*"
    domain_parts = domain.split(".")
    suffix = domain_parts[-1] if domain_parts else ""
    return f"{first}***@[redacted-domain].{suffix}" if suffix else f"{first}***@[redacted-domain]"


def is_sensitive_key(key: str) -> bool:
    normalized = key.lower()
    return any(fragment in normalized for fragment in SENSITIVE_KEY_FRAGMENTS)


def sanitize_payload(value: Any, tracker: RedactionTracker, *, depth: int = 0) -> Any:
    if depth > 5:
        tracker.note_truncated()
        return "[truncated]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return safe_preview(value, limit=MAX_SAFE_TEXT_LENGTH, tracker=tracker)
    if hasattr(value, "isoformat"):
        return iso_or_none(value)
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for raw_key, raw_value in value.items():
            key = str(raw_key)
            if is_sensitive_key(key):
                tracker.note_field()
                continue
            sanitized[key] = sanitize_payload(raw_value, tracker, depth=depth + 1)
        return sanitized
    if isinstance(value, (list, tuple, set)):
        return [sanitize_payload(item, tracker, depth=depth + 1) for item in list(value)[:25]]
    return safe_preview(value, tracker=tracker)


def missing_section() -> dict[str, Any]:
    return {"status": "missing", "reason": "not_available_yet"}


def section(section_status: str, **payload: Any) -> dict[str, Any]:
    return {"status": section_status, **payload}


async def latest_autopilot_preflight_report(
    db: AsyncSession,
    *,
    activation_id: int,
) -> AutopilotPreflightReport | None:
    result = await db.execute(
        select(AutopilotPreflightReport)
        .where(AutopilotPreflightReport.activation_request_id == activation_id)
        .order_by(AutopilotPreflightReport.created_at.desc(), AutopilotPreflightReport.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def latest_autopilot_outreach_run(
    db: AsyncSession,
    *,
    activation_id: int,
) -> AutopilotOutreachRun | None:
    result = await db.execute(
        select(AutopilotOutreachRun)
        .where(AutopilotOutreachRun.activation_request_id == activation_id)
        .order_by(AutopilotOutreachRun.created_at.desc(), AutopilotOutreachRun.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def autopilot_authorization_gate(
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
        metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
        if (
            metadata.get("kind")
            in {
                AUTOPILOT_AUTHORIZATION_KIND,
                AUTOPILOT_DISPATCH_APPROVAL_KIND,
            }
            and int(metadata.get("activation_request_id") or 0)
            == activation.id
        ):
            return gate
    return None


async def outbound_record_counts(db: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, model in TRACKED_OUTBOUND_MODELS.items():
        counts[name] = len((await db.execute(select(model.id))).scalars().all())
    return counts


def vehicle_request_summary(vehicle_request: VehicleRequest) -> dict[str, Any]:
    return section(
        "available",
        id=vehicle_request.id,
        buyer_id=vehicle_request.buyer_id,
        request_status=enum_value(vehicle_request.status),
        make=vehicle_request.make,
        model=vehicle_request.model,
        trim=vehicle_request.trim,
        year_range=vehicle_request.year_range,
        purchase_state=vehicle_request.purchase_state,
        search_city=vehicle_request.search_city,
        radius_miles=vehicle_request.radius_miles,
        target_otd=vehicle_request.target_otd,
        walk_away_otd=vehicle_request.walk_away_otd,
        finance_mode=enum_value(vehicle_request.finance_mode),
    )


def buyer_summary_safe(buyer: Buyer | None) -> dict[str, Any]:
    if buyer is None:
        return missing_section()
    return section(
        "available",
        id=buyer.id,
        active=bool(buyer.active),
        home_state=buyer.home_state,
        email_present=bool((buyer.email or "").strip()),
        email_masked=mask_email(buyer.email),
        legal_name_present=bool((buyer.legal_name or "").strip()),
    )


def activation_summary(activation: AutopilotActivationRequest) -> dict[str, Any]:
    return section(
        "available",
        id=activation.id,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation_status=activation.status,
        requested_at=iso_or_none(activation.requested_at),
        reviewed_at=iso_or_none(activation.reviewed_at),
        reviewed_by_operator_id=activation.reviewed_by_operator_id,
        requested_by_buyer_id=activation.requested_by_buyer_id,
        blocked_reason=activation.blocked_reason,
        kickoff_plan_prepared=bool(isinstance(activation.kickoff_plan_json, dict) and activation.kickoff_plan_json),
        outreach_triggered=False,
    )


def readiness_summary(activation: AutopilotActivationRequest, tracker: RedactionTracker) -> dict[str, Any]:
    snapshot = activation.readiness_snapshot_json if isinstance(activation.readiness_snapshot_json, dict) else {}
    if not snapshot:
        return missing_section()
    checklist = snapshot.get("checklist") if isinstance(snapshot.get("checklist"), list) else []
    return section(
        "available",
        ready=bool(snapshot.get("ready")),
        readiness_status=safe_preview(snapshot.get("status"), tracker=tracker),
        checklist=[
            sanitize_payload(
                {
                    "key": item.get("key"),
                    "label": item.get("label"),
                    "status": item.get("status"),
                    "required": item.get("required"),
                    "message": item.get("message"),
                },
                tracker,
            )
            for item in checklist
            if isinstance(item, dict)
        ],
        blocking_reasons=sanitize_payload(snapshot.get("blocking_reasons") or [], tracker),
        warnings=sanitize_payload(snapshot.get("warnings") or [], tracker),
        recommended_next_action=safe_preview(snapshot.get("recommended_next_action"), tracker=tracker),
    )


def kickoff_plan_summary(activation: AutopilotActivationRequest, tracker: RedactionTracker) -> dict[str, Any]:
    plan = activation.kickoff_plan_json if isinstance(activation.kickoff_plan_json, dict) else {}
    if not plan:
        return missing_section()
    return section(
        "available",
        plan_only=plan.get("plan_only") is True,
        outreach_triggered=False,
        recommended_first_channel=safe_preview(plan.get("recommended_first_channel"), tracker=tracker),
        recommended_next_internal_action=safe_preview(plan.get("recommended_next_internal_action"), tracker=tracker),
        missing_data=sanitize_payload(plan.get("missing_data") or [], tracker),
        forbidden_actions=sanitize_payload(plan.get("forbidden_actions") or [], tracker),
        policy_reminders=sanitize_payload(plan.get("policy_reminders") or [], tracker),
        buyer_approval_reminders=sanitize_payload(plan.get("buyer_approval_reminders") or [], tracker),
    )


def kickoff_draft_summary(activation: AutopilotActivationRequest, tracker: RedactionTracker) -> dict[str, Any]:
    plan = activation.kickoff_plan_json if isinstance(activation.kickoff_plan_json, dict) else {}
    packet = plan.get("kickoff_draft_packet") if isinstance(plan.get("kickoff_draft_packet"), dict) else {}
    if not packet:
        return missing_section()
    policy = packet.get("policy_decision_json") if isinstance(packet.get("policy_decision_json"), dict) else {}
    template_id = packet.get("template_id")
    template_version = packet.get("template_version")
    draft_fingerprint = packet.get("draft_fingerprint")
    policy_fingerprint = policy.get("policy_checked_draft_fingerprint") or packet.get("policy_checked_draft_fingerprint")
    metadata_available = bool(template_id and template_version and draft_fingerprint)
    if not metadata_available:
        policy_alignment_status = "legacy_packet_without_template_metadata"
    elif not policy_fingerprint:
        policy_alignment_status = "policy_check_metadata_missing"
    elif policy_fingerprint == draft_fingerprint:
        policy_alignment_status = "policy_checked_current_fingerprint"
    else:
        policy_alignment_status = "policy_fingerprint_mismatch"
    return section(
        "available",
        draft_status=safe_preview(packet.get("draft_status"), tracker=tracker),
        prepared_at=safe_preview(packet.get("prepared_at"), tracker=tracker),
        template_metadata_status="available" if metadata_available else "missing",
        template_metadata_reason=None if metadata_available else "legacy_packet_without_template_metadata",
        template_id=safe_preview(template_id, tracker=tracker),
        template_version=safe_preview(template_version, tracker=tracker),
        template_purpose=safe_preview(packet.get("template_purpose"), tracker=tracker),
        template_risk_level=safe_preview(packet.get("template_risk_level"), tracker=tracker),
        requires_policy_check=packet.get("requires_policy_check") is True,
        allowed_channels=sanitize_payload(packet.get("allowed_channels") or [], tracker),
        template_inputs_summary=sanitize_payload(packet.get("template_inputs_summary") or {}, tracker),
        draft_fingerprint=safe_preview(draft_fingerprint, tracker=tracker),
        draft_fingerprint_short=safe_preview(str(draft_fingerprint or "")[:19], tracker=tracker),
        policy_checked_at=safe_preview(policy.get("policy_checked_at") or packet.get("policy_checked_at"), tracker=tracker),
        policy_checked_template_id=safe_preview(policy.get("policy_checked_template_id") or packet.get("policy_checked_template_id"), tracker=tracker),
        policy_checked_template_version=safe_preview(
            policy.get("policy_checked_template_version") or packet.get("policy_checked_template_version"),
            tracker=tracker,
        ),
        policy_checked_draft_fingerprint=safe_preview(policy_fingerprint, tracker=tracker),
        policy_alignment_status=policy_alignment_status,
        subject_preview=safe_preview(packet.get("subject"), limit=160, tracker=tracker),
        draft_excerpt=safe_preview(packet.get("body_text"), limit=240, tracker=tracker),
        webform_excerpt=safe_preview(packet.get("webform_message_preview"), limit=240, tracker=tracker),
        excerpt_capped=True,
        disclosure_present=bool((packet.get("disclosure_text") or "").strip()),
        forbidden_side_effects_confirmed=packet.get("forbidden_side_effects_confirmed") is True,
        policy_summary={
            "allowed": bool(policy.get("allowed")),
            "severity": policy.get("severity"),
            "reason": safe_preview(policy.get("reason"), tracker=tracker),
            "requires_buyer_approval": bool(policy.get("requires_buyer_approval")),
        },
        blocking_reasons=sanitize_payload(packet.get("blocking_reasons") or [], tracker),
    )


def authorization_summary(
    activation: AutopilotActivationRequest,
    gate: ApprovalGate | None,
    tracker: RedactionTracker,
) -> dict[str, Any]:
    plan = activation.kickoff_plan_json if isinstance(activation.kickoff_plan_json, dict) else {}
    snapshot = plan.get("autopilot_authorization") if isinstance(plan.get("autopilot_authorization"), dict) else {}
    if not snapshot and gate is None:
        return missing_section()
    scope = gate.metadata_json if gate is not None and isinstance(gate.metadata_json, dict) else snapshot.get("scope_summary")
    safe_scope = sanitize_payload(scope if isinstance(scope, dict) else {}, tracker)
    return section(
        "available",
        authorization_status=safe_preview(snapshot.get("status") or enum_value(gate.status if gate is not None else None), tracker=tracker),
        approval_gate_id=gate.id if gate is not None else snapshot.get("approval_gate_id"),
        approval_gate_status=enum_value(gate.status) if gate is not None else snapshot.get("approval_gate_status"),
        gate_type=enum_value(gate.gate_type) if gate is not None else snapshot.get("gate_type"),
        requested_at=iso_or_none(gate.created_at) if gate is not None else snapshot.get("requested_at"),
        decided_at=iso_or_none(gate.decided_at) if gate is not None else snapshot.get("decided_at"),
        outreach_triggered=False,
        forbidden_side_effects_confirmed=True,
        scope_summary=safe_scope,
    )


def final_preflight_summary(report: AutopilotPreflightReport | None, tracker: RedactionTracker) -> dict[str, Any]:
    if report is None:
        return missing_section()
    readiness = report.readiness_snapshot_json if isinstance(report.readiness_snapshot_json, dict) else {}
    policy = report.policy_decision_json if isinstance(report.policy_decision_json, dict) else {}
    return section(
        "available",
        id=report.id,
        preflight_status=report.status,
        recommended_first_channel=report.recommended_first_channel,
        created_at=iso_or_none(report.created_at),
        checks=sanitize_payload(readiness.get("checks") or {}, tracker),
        blocked_reasons=sanitize_payload(report.blocked_reasons_json or [], tracker),
        warnings=sanitize_payload(report.warnings_json or [], tracker),
        forbidden_side_effects_confirmed=bool(report.forbidden_side_effects_confirmed),
        side_effect_counts=sanitize_payload(report.side_effect_counts_json or {}, tracker),
        policy_summary={
            "allowed": bool(policy.get("allowed")),
            "severity": policy.get("severity"),
            "reason": safe_preview(policy.get("reason"), tracker=tracker),
            "requires_buyer_approval": bool(policy.get("requires_buyer_approval")),
        },
        channel_health_summary=sanitize_payload(report.channel_health_snapshot_json or {}, tracker),
    )


def staged_run_summary(run: AutopilotOutreachRun | None, tracker: RedactionTracker) -> dict[str, Any]:
    if run is None:
        return missing_section()
    dealer_plan = run.dealer_channel_plan_json if isinstance(run.dealer_channel_plan_json, dict) else {}
    return section(
        "available",
        id=run.id,
        run_status=run.status,
        preflight_report_id=run.preflight_report_id,
        recommended_first_channel=run.recommended_first_channel,
        staged_at=iso_or_none(run.staged_at),
        expires_at=iso_or_none(run.expires_at),
        cancelled_at=iso_or_none(run.cancelled_at),
        cancel_reason=safe_preview(run.cancel_reason, tracker=tracker),
        execution_enabled=dealer_plan.get("execution_enabled") is True,
        forbidden_side_effects_confirmed=bool(run.forbidden_side_effects_confirmed),
        side_effect_counts=sanitize_payload(run.side_effect_counts_json or {}, tracker),
        launch_eligibility=sanitize_payload(dealer_plan.get("launch_eligibility") or {}, tracker),
        last_lifecycle_action=sanitize_payload(dealer_plan.get("last_lifecycle_action") or {}, tracker),
        last_revalidation=sanitize_payload(dealer_plan.get("last_revalidation") or {}, tracker),
    )


def launch_eligibility_summary(
    report: AutopilotPreflightReport | None,
    run: AutopilotOutreachRun | None,
    tracker: RedactionTracker,
) -> dict[str, Any]:
    sources: list[dict[str, Any]] = []
    if report is not None and isinstance(report.readiness_snapshot_json, dict):
        value = report.readiness_snapshot_json.get("launch_eligibility")
        if isinstance(value, dict) and value:
            sources.append({"source": "final_preflight", **value})
    if run is not None and isinstance(run.dealer_channel_plan_json, dict):
        value = run.dealer_channel_plan_json.get("launch_eligibility")
        if isinstance(value, dict) and value:
            sources.append({"source": "staged_run", **value})
        revalidation = run.dealer_channel_plan_json.get("last_revalidation")
        if isinstance(revalidation, dict) and isinstance(revalidation.get("launch_eligibility"), dict):
            sources.append({"source": "latest_revalidation", **revalidation["launch_eligibility"]})
    if not sources:
        return missing_section()
    latest = sources[-1]
    return section(
        "available",
        source=latest.get("source"),
        eligibility_status=safe_preview(latest.get("status"), tracker=tracker),
        allowed=latest.get("allowed") is True,
        state_code=safe_preview(latest.get("state_code"), tracker=tracker),
        channel=safe_preview(latest.get("channel"), tracker=tracker),
        disclosure_version=safe_preview(latest.get("disclosure_version"), tracker=tracker),
        reason=safe_preview(latest.get("reason"), tracker=tracker),
        matched_rule_id=latest.get("matched_rule_id"),
        sources=sanitize_payload(sources, tracker),
    )


async def audit_event_summary(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    report: AutopilotPreflightReport | None,
    run: AutopilotOutreachRun | None,
    tracker: RedactionTracker,
) -> dict[str, Any]:
    entity_ids = {str(activation.id)}
    if report is not None:
        entity_ids.add(str(report.id))
    if run is not None:
        entity_ids.add(str(run.id))
    result = await db.execute(
        select(AuditEvent)
        .where(
            or_(
                AuditEvent.buyer_id == activation.buyer_id,
                AuditEvent.entity_id.in_(entity_ids),
            )
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(MAX_EVENT_COUNT)
    )
    events = result.scalars().all()
    return section(
        "available",
        total_returned=len(events),
        limit=MAX_EVENT_COUNT,
        events=[
            {
                "id": event.id,
                "actor_type": enum_value(event.actor_type),
                "event_type": event.event_type,
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "created_at": iso_or_none(event.created_at),
                "payload_summary": sanitize_payload(event.payload_json or {}, tracker),
            }
            for event in events
        ],
    )


async def product_event_summary(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    report: AutopilotPreflightReport | None,
    run: AutopilotOutreachRun | None,
    tracker: RedactionTracker,
) -> dict[str, Any]:
    entity_ids = {str(activation.id)}
    if report is not None:
        entity_ids.add(str(report.id))
    if run is not None:
        entity_ids.add(str(run.id))
    result = await db.execute(
        select(ProductEvent)
        .where(
            or_(
                ProductEvent.buyer_id == activation.buyer_id,
                ProductEvent.vehicle_request_id == activation.vehicle_request_id,
                ProductEvent.entity_id.in_(entity_ids),
            )
        )
        .order_by(ProductEvent.created_at.desc(), ProductEvent.id.desc())
        .limit(MAX_EVENT_COUNT)
    )
    events = result.scalars().all()
    return section(
        "available",
        total_returned=len(events),
        limit=MAX_EVENT_COUNT,
        events=[
            {
                "id": event.id,
                "event_name": event.event_name,
                "actor_type": event.actor_type,
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "source": safe_preview(event.source, tracker=tracker),
                "route": safe_preview(event.route, tracker=tracker),
                "created_at": iso_or_none(event.created_at),
                "properties_summary": sanitize_payload(event.properties_json or {}, tracker),
            }
            for event in events
        ],
    )


async def no_outbound_side_effect_summary(
    db: AsyncSession,
    *,
    report: AutopilotPreflightReport | None,
    run: AutopilotOutreachRun | None,
    tracker: RedactionTracker,
) -> dict[str, Any]:
    current_counts = await outbound_record_counts(db)
    live_dispatch_count = 0
    if run is not None:
        live_dispatch_count = int(
            (
                await db.execute(
                    select(func.count(AutopilotDispatch.id)).where(
                        AutopilotDispatch.outreach_run_id == run.id,
                        AutopilotDispatch.provider_name.is_not(None),
                        AutopilotDispatch.provider_name.notin_(("stub", "noop")),
                    )
                )
            ).scalar_one()
        )
    latest_recorded = {}
    source = None
    if run is not None and isinstance(run.side_effect_counts_json, dict) and run.side_effect_counts_json:
        latest_recorded = run.side_effect_counts_json
        source = "staged_run"
    elif report is not None and isinstance(report.side_effect_counts_json, dict) and report.side_effect_counts_json:
        latest_recorded = report.side_effect_counts_json
        source = "final_preflight"
    return section(
        "available",
        tracked_tables=list(TRACKED_OUTBOUND_MODELS.keys()),
        current_counts=current_counts,
        latest_recorded_source=source,
        latest_recorded=sanitize_payload(latest_recorded, tracker),
        current_total=sum(current_counts.values()),
        scoped_live_dispatch_count=live_dispatch_count,
        no_live_outreach_performed=live_dispatch_count == 0,
    )


async def dispatch_execution_summary(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun | None,
    tracker: RedactionTracker,
) -> dict[str, Any]:
    if run is None:
        return section("missing", reason="No outreach run is staged.")
    result = await db.execute(
        select(AutopilotDispatch)
        .where(AutopilotDispatch.outreach_run_id == run.id)
        .order_by(AutopilotDispatch.created_at.asc(), AutopilotDispatch.id.asc())
    )
    dispatches = result.scalars().all()
    providers = sorted({str(item.provider_name or "unknown") for item in dispatches})
    statuses: dict[str, int] = {}
    for item in dispatches:
        statuses[item.status] = statuses.get(item.status, 0) + 1
    return section(
        "available",
        total_dispatches=len(dispatches),
        live_dispatches=sum(
            1 for item in dispatches if item.provider_name not in {None, "stub", "noop"}
        ),
        providers=providers,
        statuses=statuses,
        dispatches=[
            {
                "id": item.id,
                "status": item.status,
                "provider": item.provider_name,
                "channel": item.channel,
                "touch_kind": item.touch_kind,
                "touch_sequence": item.touch_sequence,
                "approval_digest_id": item.approval_digest_id,
                "approval_gate_id": item.approval_gate_id,
                "payment_source_type": item.payment_source_type,
                "payment_link_present": bool(item.activation_payment_id or item.purchase_id),
                "disclosure_version": item.disclosure_version,
                "attempt_count": item.attempt_count,
                "sent_at": iso_or_none(item.sent_at),
                "blocked_reason_code": item.blocked_reason_code,
                "receipt": sanitize_payload(
                    item.redacted_provider_receipt_json or {},
                    tracker,
                ),
            }
            for item in dispatches
        ],
    )


async def delivery_event_summary(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun | None,
) -> dict[str, Any]:
    if run is None:
        return section("missing", reason="No outreach run is staged.")
    result = await db.execute(
        select(EmailDeliveryEvent)
        .join(Message, EmailDeliveryEvent.message_id == Message.id)
        .where(Message.autopilot_outreach_run_id == run.id)
        .order_by(EmailDeliveryEvent.occurred_at.asc(), EmailDeliveryEvent.id.asc())
    )
    events = result.scalars().all()
    event_types: dict[str, int] = {}
    providers: set[str] = set()
    signature_verified_count = 0
    for event in events:
        event_types[event.event_type] = event_types.get(event.event_type, 0) + 1
        providers.add(event.provider)
        if bool((event.payload_json or {}).get("signature_verified")):
            signature_verified_count += 1
    return section(
        "available",
        total_events=len(events),
        providers=sorted(providers),
        event_types=event_types,
        signature_verified_count=signature_verified_count,
        first_event_at=iso_or_none(events[0].occurred_at) if events else None,
        last_event_at=iso_or_none(events[-1].occurred_at) if events else None,
        raw_provider_payloads_excluded=True,
    )


async def inbound_round_trip_summary(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun | None,
) -> dict[str, Any]:
    if run is None:
        return section("missing", reason="No outreach run is staged.")
    inbound_messages = (
        (
            await db.execute(
                select(Message).where(
                    Message.autopilot_outreach_run_id == run.id,
                    Message.direction == MessageDirection.INBOUND,
                )
            )
        )
        .scalars()
        .all()
    )
    quote_count = int(
        (
            await db.execute(
                select(func.count(Quote.id)).where(
                    Quote.autopilot_outreach_run_id == run.id
                )
            )
        ).scalar_one()
    )
    parse_statuses: dict[str, int] = {}
    providers: set[str] = set()
    for message in inbound_messages:
        parse_status = str(message.parse_status or "unknown")
        parse_statuses[parse_status] = parse_statuses.get(parse_status, 0) + 1
        providers.add(str(message.provider or "unknown"))
    return section(
        "available",
        inbound_message_count=len(inbound_messages),
        parsed_quote_count=quote_count,
        providers=sorted(providers),
        parse_statuses=parse_statuses,
        round_trip_complete=bool(inbound_messages and quote_count),
        raw_messages_excluded=True,
        contact_addresses_excluded=True,
    )


def privacy_redaction_summary(tracker: RedactionTracker) -> dict[str, Any]:
    return section(
        "available",
        sensitive_fields_redacted=tracker.field_count,
        sensitive_strings_redacted=tracker.string_count,
        long_values_truncated=tracker.truncated_count,
        categories=sorted(tracker.categories),
        max_text_preview_chars=MAX_SAFE_TEXT_LENGTH,
        raw_payloads_excluded=True,
        full_contact_details_excluded=True,
    )


def markdown_summary(pack: dict[str, Any]) -> str:
    activation = pack.get("activation_summary") if isinstance(pack.get("activation_summary"), dict) else {}
    preflight = pack.get("final_preflight_summary") if isinstance(pack.get("final_preflight_summary"), dict) else {}
    side_effects = pack.get("no_outbound_side_effect_summary") if isinstance(pack.get("no_outbound_side_effect_summary"), dict) else {}
    dispatches = pack.get("dispatch_execution_summary") if isinstance(pack.get("dispatch_execution_summary"), dict) else {}
    deliveries = pack.get("delivery_event_summary") if isinstance(pack.get("delivery_event_summary"), dict) else {}
    inbound = pack.get("inbound_round_trip_summary") if isinstance(pack.get("inbound_round_trip_summary"), dict) else {}
    live_performed = not bool(side_effects.get("no_live_outreach_performed", True))
    return "\n".join(
        [
            "# Autopilot Compliance Evidence Pack",
            "",
            f"- Evidence pack: {pack.get('evidence_pack_id')}",
            f"- Activation status: {activation.get('activation_status', 'unknown')}",
            f"- Final preflight: {preflight.get('preflight_status', 'missing')}",
            f"- Run-scoped dispatches: {dispatches.get('total_dispatches', 'unknown')}",
            f"- Delivery events: {deliveries.get('total_events', 'unknown')}",
            f"- Inbound messages: {inbound.get('inbound_message_count', 'unknown')}",
            (
                "- Live dispatch evidence is present; provider receipts and message content are redacted."
                if live_performed
                else "- Evidence pack only; no live outbound action is recorded for this run."
            ),
        ]
    )


async def build_autopilot_evidence_pack(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    staged_run: AutopilotOutreachRun | None = None,
) -> dict[str, Any]:
    tracker = RedactionTracker()
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    buyer = await db.get(Buyer, activation.buyer_id)
    if vehicle_request is None:
        raise ValueError("Vehicle request not found for activation")

    preflight = await latest_autopilot_preflight_report(db, activation_id=activation.id)
    run = staged_run or await latest_autopilot_outreach_run(db, activation_id=activation.id)
    gate = await autopilot_authorization_gate(db, activation=activation)
    generated_at = utc_now()
    run_ref = run.id if run is not None else "none"
    evidence_pack_id = "autopilot-evidence-" + sha256(f"{activation.id}:{run_ref}".encode("utf-8")).hexdigest()[:16]

    pack: dict[str, Any] = {
        "evidence_pack_id": evidence_pack_id,
        "generated_at": generated_at.isoformat(),
        "activation_request_id": activation.id,
        "staged_run_id": run.id if run is not None else None,
        "vehicle_request_summary": vehicle_request_summary(vehicle_request),
        "buyer_summary_safe": buyer_summary_safe(buyer),
        "activation_summary": activation_summary(activation),
        "readiness_summary": readiness_summary(activation, tracker),
        "kickoff_plan_summary": kickoff_plan_summary(activation, tracker),
        "kickoff_draft_summary": kickoff_draft_summary(activation, tracker),
        "authorization_summary": authorization_summary(activation, gate, tracker),
        "final_preflight_summary": final_preflight_summary(preflight, tracker),
        "staged_run_summary": staged_run_summary(run, tracker),
        "launch_eligibility_summary": launch_eligibility_summary(preflight, run, tracker),
        "dispatch_execution_summary": await dispatch_execution_summary(db, run=run, tracker=tracker),
        "delivery_event_summary": await delivery_event_summary(db, run=run),
        "inbound_round_trip_summary": await inbound_round_trip_summary(db, run=run),
        "no_outbound_side_effect_summary": await no_outbound_side_effect_summary(db, report=preflight, run=run, tracker=tracker),
        "audit_event_summary": await audit_event_summary(db, activation=activation, report=preflight, run=run, tracker=tracker),
        "product_event_summary": await product_event_summary(db, activation=activation, report=preflight, run=run, tracker=tracker),
    }
    pack["privacy_redaction_summary"] = privacy_redaction_summary(tracker)
    pack["markdown_summary"] = markdown_summary(pack)
    return pack
