from __future__ import annotations

import hashlib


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
