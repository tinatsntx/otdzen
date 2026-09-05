"""Configuration readiness, not a claim of provider delivery or legal approval."""
import os

from services.orchestrator.live_execution_providers import resolve_autopilot_execution_transport


def worker_readiness() -> dict:
    reasons = []
    for flag, default in (("OTDZEN_WORKER_ENABLE_AUTOPILOT_LOOP", "false"), ("OTDZEN_WORKER_ENABLE_BUYER_NOTIFICATIONS", "true"), ("OTDZEN_PILOT_REFUNDS_ENABLED", "false")):
        if os.getenv(flag, default).lower() not in {"true", "1", "yes", "on"}:
            reasons.append(flag.lower() + "_required")
    if not os.getenv("OTDZEN_NOTIFICATION_UNSUBSCRIBE_SECRET", "").strip():
        reasons.append("notification_signing_secret_missing")
    if os.getenv("EMAIL_BASE_URL", "").rstrip("/") != "https://otdzen.app":
        reasons.append("notification_public_origin_mismatch")
    try:
        provider = resolve_autopilot_execution_transport()
        if not provider.network_delivery or "email" not in provider.supported_channels:
            reasons.append("guarded_email_provider_required")
    except Exception:
        reasons.append("guarded_email_provider_not_ready")
    return {"ready": not reasons, "reasons": reasons, "external_provider_calls": 0,
            "legal_review_checked": False, "provider_acceptance_verified": False}
