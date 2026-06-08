from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import AutopilotActivationRequest, AutopilotOutreachRun, VehicleRequest
from services.billing.autopilot_activation import (
    PAYMENT_LIVE_ELIGIBLE_STATUSES,
    autopilot_stripe_config,
    ensure_autopilot_activation_payment,
    payment_gate_summary,
)
from services.identity.stripe_identity import (
    SMS_CONSENT_OPTED_IN,
    get_identity_verification,
    get_sms_consent,
    identity_gate_summary,
)
from services.orchestrator.autopilot_execution_readiness import (
    READY_STATUS,
    evaluate_autopilot_final_outreach_readiness,
)
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    get_execution_provider_manifest_entry,
)


CHANNEL_PROVIDER_NAMES: dict[str, tuple[str, ...]] = {
    "email": ("sendgrid", "private_email"),
    "webform": ("webform",),
    "sms": ("twilio_sms",),
    "chat": ("webform",),
    "voice": ("voice",),
}


def _json_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _requested_channels(run: AutopilotOutreachRun, final_readiness: dict[str, Any] | None) -> tuple[str, ...]:
    channels: set[str] = set()
    if run.recommended_first_channel:
        channels.add(str(run.recommended_first_channel).strip().lower())
    summary = _json_dict((final_readiness or {}).get("summary"))
    for key in ("recommended_first_channel", "channel", "requested_channel"):
        if summary.get(key):
            channels.add(str(summary[key]).strip().lower())
    dealer_plan = _json_dict(run.dealer_channel_plan_json)
    if dealer_plan.get("recommended_first_channel"):
        channels.add(str(dealer_plan["recommended_first_channel"]).strip().lower())
    if not channels:
        channels.add("email")
    return tuple(sorted(channel for channel in channels if channel))


def autopilot_live_execution_gate_idempotency_key(
    *,
    run_id: int,
    activation_request_id: int,
    payment_gate_id: int | None,
    payment_status: str,
    identity_verification_id: int | None = None,
    identity_status: str = "not_started",
    sms_consent_status: str = "not_set",
) -> str:
    raw = f"{run_id}:{activation_request_id}:{payment_gate_id}:{payment_status}:{identity_verification_id}:{identity_status}:{sms_consent_status}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"autopilot_live_execution_gate:{run_id}:{digest}"


def _canary_target_refs(
    run: AutopilotOutreachRun,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest | None,
    channels: tuple[str, ...],
) -> set[str]:
    refs = {
        f"run:{run.id}",
        f"outreach_run:{run.id}",
        f"activation:{activation.id}",
        f"buyer:{activation.buyer_id}",
        f"vehicle_request:{run.vehicle_request_id}",
        f"request:{run.vehicle_request_id}",
    }
    state_code = str(getattr(vehicle_request, "purchase_state", "") or "").strip().upper()
    if state_code:
        refs.add(f"state:{state_code.lower()}")
    refs.update(f"channel:{channel}" for channel in channels)
    return refs


async def evaluate_autopilot_live_execution_gate(
    db: AsyncSession,
    *,
    outreach_run_id: int,
) -> dict[str, Any] | None:
    config = autopilot_stripe_config()
    run = await db.get(AutopilotOutreachRun, outreach_run_id)
    if run is None:
        return None
    activation = await db.get(AutopilotActivationRequest, run.activation_request_id)
    if activation is None:
        return None
    vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
    payment = await ensure_autopilot_activation_payment(db, activation=activation, config=config)
    payment_gate = payment_gate_summary(payment, config=config)
    identity_record = await get_identity_verification(
        db,
        buyer_id=activation.buyer_id,
        vehicle_request_id=run.vehicle_request_id,
    )
    sms_consent = await get_sms_consent(
        db,
        buyer_id=activation.buyer_id,
        vehicle_request_id=run.vehicle_request_id,
    )
    identity_gate = identity_gate_summary(identity_record, consent=sms_consent, activation=activation)
    final_readiness = await evaluate_autopilot_final_outreach_readiness(db, outreach_run_id=run.id)
    channels = _requested_channels(run, final_readiness)

    blocking_reasons: list[str] = []
    warnings: list[str] = []
    if final_readiness is None:
        blocking_reasons.append("Final outreach readiness is missing.")
    elif final_readiness.get("status") != READY_STATUS or final_readiness.get("ready") is not True:
        blocking_reasons.append("Final outreach readiness must pass immediately before live execution.")

    if payment.status not in PAYMENT_LIVE_ELIGIBLE_STATUSES:
        blocking_reasons.append("Stripe activation payment must be authorized or paid before live Autopilot outreach.")
    blocking_reasons.extend(identity_gate.get("blocked_reasons") or [])
    if "sms" in channels and identity_gate.get("sms_consent_status") != SMS_CONSENT_OPTED_IN:
        blocking_reasons.append("Buyer must opt in to SMS before live Autopilot SMS outreach.")
    if config.global_kill_switch:
        blocking_reasons.append("Autopilot global live-execution kill switch is on.")
    if not config.live_outreach_enabled:
        blocking_reasons.append("Autopilot live outreach is disabled by environment.")

    state_code = str(getattr(vehicle_request, "purchase_state", "") or "").strip().upper()
    if config.allowed_states and state_code not in {state.upper() for state in config.allowed_states}:
        blocking_reasons.append(f"Purchase state {state_code or 'unknown'} is not in the Autopilot live allowlist.")
    if config.allowed_channels:
        disallowed = [channel for channel in channels if channel not in config.allowed_channels]
        if disallowed:
            blocking_reasons.append(f"Requested channel(s) are not in the Autopilot live allowlist: {', '.join(disallowed)}.")

    for channel in channels:
        if not config.channel_live_flags.get(channel, False):
            blocking_reasons.append(f"Autopilot {channel} live provider flag is disabled.")
        provider_names = CHANNEL_PROVIDER_NAMES.get(channel, ())
        approved_provider = False
        for provider_name in provider_names:
            entry = get_execution_provider_manifest_entry(provider_name)
            approved_provider = approved_provider or bool(
                entry is not None
                and entry.approval_status == EXECUTION_PROVIDER_APPROVAL_APPROVED
                and entry.live_outbound_enabled
                and entry.external_provider_enabled
                and entry.creates_outbound_records
            )
        if not approved_provider:
            blocking_reasons.append(f"No approved live Autopilot execution provider is available for {channel}.")

    if config.internal_canary_enabled:
        warnings.append("Internal canary mode is enabled, but this gate still requires payment, allowlists, and provider approval.")
        allowed_canary_targets = {target.strip().lower() for target in config.internal_canary_targets if target.strip()}
        if not allowed_canary_targets:
            blocking_reasons.append("Internal canary mode requires an approved internal/test target allowlist.")
        elif _canary_target_refs(run, activation, vehicle_request, channels).isdisjoint(allowed_canary_targets):
            blocking_reasons.append("Internal canary target is not in the approved internal/test target allowlist.")

    ready = not blocking_reasons
    status = "ready_for_live_execution" if ready else "blocked"
    return {
        "outreach_run_id": run.id,
        "activation_request_id": activation.id,
        "vehicle_request_id": run.vehicle_request_id,
        "status": status,
        "ready": ready,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "payment_gate": payment_gate,
        "identity_gate": identity_gate,
        "final_readiness": final_readiness or {},
        "requested_channels": list(channels),
        "live_outreach_enabled": config.live_outreach_enabled,
        "global_kill_switch": config.global_kill_switch,
        "internal_canary_enabled": config.internal_canary_enabled,
        "allowed_states": list(config.allowed_states),
        "allowed_channels": list(config.allowed_channels),
        "channel_live_flags": config.channel_live_flags,
        "external_provider_called": False,
        "outbound_record_created": False,
        "outreach_triggered": False,
        "idempotency_key": autopilot_live_execution_gate_idempotency_key(
            run_id=run.id,
            activation_request_id=activation.id,
            payment_gate_id=payment.id,
            payment_status=payment.status,
            identity_verification_id=identity_gate.get("buyer_identity_verification_id"),
            identity_status=str(identity_gate.get("identity_status") or "not_started"),
            sms_consent_status=str(identity_gate.get("sms_consent_status") or "not_set"),
        ),
        "recommended_next_action": (
            "Live execution gate passed, but provider execution still requires the separately approved execution adapter path."
            if ready
            else blocking_reasons[0]
        ),
    }
