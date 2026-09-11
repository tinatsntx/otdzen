from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from typing import Any
from urllib import parse, request

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationRequest,
    Buyer,
    BuyerCommunicationConsent,
    BuyerContactMethod,
    BuyerIdentityVerification,
    SmsMessage,
    VehicleRequest,
)
from services.billing.autopilot_activation import STRIPE_API_VERSION, verify_stripe_webhook_signature
from services.messaging.sms_bridge import normalize_sms_phone
from services.messaging.sms_consent import SMS_OPT_IN_TEXT, SMS_OPT_IN_TEXT_VERSION


IDENTITY_STATUS_NOT_STARTED = "not_started"
IDENTITY_STATUS_REQUIRES_INPUT = "requires_input"
IDENTITY_STATUS_PROCESSING = "processing"
IDENTITY_STATUS_VERIFIED = "verified"
IDENTITY_STATUS_CANCELED = "canceled"
IDENTITY_STATUS_REDACTED = "redacted"
IDENTITY_REUSABLE_STATUSES = frozenset({IDENTITY_STATUS_NOT_STARTED, IDENTITY_STATUS_REQUIRES_INPUT})
IDENTITY_TERMINAL_STATUSES = frozenset({IDENTITY_STATUS_VERIFIED, IDENTITY_STATUS_CANCELED, IDENTITY_STATUS_REDACTED})

SMS_CONSENT_NOT_SET = "not_set"
SMS_CONSENT_OPTED_IN = "opted_in"
SMS_CONSENT_DECLINED = "declined"
SMS_CONSENT_REVOKED = "revoked"
SMS_CONSENT_DECIDED_STATUSES = frozenset({SMS_CONSENT_OPTED_IN, SMS_CONSENT_DECLINED, SMS_CONSENT_REVOKED})


@dataclass(frozen=True)
class StripeIdentityConfig:
    enabled: bool
    mode: str
    api_version: str
    secret_key: str | None
    webhook_secret: str | None
    verification_flow_id: str | None
    verification_link: str | None
    app_url: str

    @property
    def runtime_configured(self) -> bool:
        return bool(self.secret_key and self.verification_flow_id and self.mode in {"test", "live"})

    @property
    def session_available(self) -> bool:
        return self.enabled and (self.mode == "mock" or self.runtime_configured)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def stripe_identity_config() -> StripeIdentityConfig:
    flow_id = os.environ.get("STRIPE_IDENTITY_VERIFICATION_FLOW_ID", "").strip() or None
    secret_key = (
        os.environ.get("STRIPE_SECRET_KEY", "").strip()
        or os.environ.get("OTDZEN_STRIPE_SECRET_KEY", "").strip()
        or None
    )
    default_mode = "live" if secret_key and flow_id else "disabled"
    mode = (
        os.environ.get("OTDZEN_STRIPE_IDENTITY_MODE", "").strip().lower()
        or os.environ.get("STRIPE_IDENTITY_MODE", "").strip().lower()
        or default_mode
    )
    if mode not in {"disabled", "mock", "test", "live"}:
        mode = "disabled"
    app_url = (
        os.environ.get("OTDZEN_APP_URL", "").strip()
        or os.environ.get("APP_BASE_URL", "").strip()
        or os.environ.get("NEXT_PUBLIC_SITE_URL", "").strip()
        or "http://127.0.0.1:3000"
    ).rstrip("/")
    return StripeIdentityConfig(
        enabled=_env_bool("OTDZEN_STRIPE_IDENTITY_GATE_ENABLED", bool(flow_id)),
        mode=mode,
        api_version=os.environ.get("OTDZEN_STRIPE_API_VERSION", STRIPE_API_VERSION).strip() or STRIPE_API_VERSION,
        secret_key=secret_key,
        webhook_secret=(
            os.environ.get("STRIPE_IDENTITY_WEBHOOK_SECRET", "").strip()
            or os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
            or os.environ.get("OTDZEN_STRIPE_WEBHOOK_SECRET", "").strip()
            or None
        ),
        verification_flow_id=flow_id,
        verification_link=os.environ.get("STRIPE_IDENTITY_VERIFICATION_LINK", "").strip() or None,
        app_url=app_url,
    )


def default_identity_return_url(vehicle_request_id: int, *, config: StripeIdentityConfig | None = None) -> str:
    config = config or stripe_identity_config()
    return f"{config.app_url}/autopilot/identity/complete?request_id={vehicle_request_id}"


def identity_verification_idempotency_key(*, buyer_id: int, vehicle_request_id: int, flow_id: str | None) -> str:
    raw = f"{buyer_id}:{vehicle_request_id}:{flow_id or 'default'}:stripe_identity_v1"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"buyer_identity_verification:{buyer_id}:{vehicle_request_id}:{digest}"


def normalized_identity_hash(value: str | None, *, kind: str) -> str | None:
    candidate = (value or "").strip()
    if not candidate:
        return None
    if kind == "phone":
        candidate = normalize_sms_phone(candidate) or candidate
    elif kind == "email":
        candidate = candidate.lower()
    salt = (
        os.environ.get("OTDZEN_IDENTITY_HASH_SALT", "").strip()
        or os.environ.get("OTDZEN_API_INTERNAL_KEY", "").strip()
        or "otdzen-identity-v1"
    )
    return hashlib.sha256(f"{salt}:{kind}:{candidate}".encode("utf-8")).hexdigest()


def phone_last4(value: str | None) -> str | None:
    normalized = normalize_sms_phone(value)
    if not normalized:
        return None
    digits = "".join(ch for ch in normalized if ch.isdigit())
    return digits[-4:] if len(digits) >= 4 else None


async def get_identity_verification(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int,
) -> BuyerIdentityVerification | None:
    result = await db.execute(
        select(BuyerIdentityVerification)
        .where(
            BuyerIdentityVerification.buyer_id == buyer_id,
            BuyerIdentityVerification.vehicle_request_id == vehicle_request_id,
        )
        .order_by(BuyerIdentityVerification.created_at.desc(), BuyerIdentityVerification.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_sms_consent(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int | None,
    channel: str = "sms",
    purpose: str = "autopilot_status",
) -> BuyerCommunicationConsent | None:
    result = await db.execute(
        select(BuyerCommunicationConsent)
        .where(
            BuyerCommunicationConsent.buyer_id == buyer_id,
            BuyerCommunicationConsent.vehicle_request_id == vehicle_request_id,
            BuyerCommunicationConsent.channel == channel,
            BuyerCommunicationConsent.purpose == purpose,
        )
        .order_by(BuyerCommunicationConsent.updated_at.desc(), BuyerCommunicationConsent.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_autopilot_activation_for_identity_gate(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int,
) -> AutopilotActivationRequest | None:
    result = await db.execute(
        select(AutopilotActivationRequest)
        .where(
            AutopilotActivationRequest.buyer_id == buyer_id,
            AutopilotActivationRequest.vehicle_request_id == vehicle_request_id,
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


def _status_history(record: BuyerIdentityVerification) -> list[dict[str, Any]]:
    return list(record.status_history_json or []) if isinstance(record.status_history_json, list) else []


def _metadata(record: BuyerIdentityVerification) -> dict[str, Any]:
    return dict(record.metadata_json or {}) if isinstance(record.metadata_json, dict) else {}


def _processed_event_ids(record: BuyerIdentityVerification) -> set[str]:
    metadata = _metadata(record)
    return {str(value) for value in metadata.get("processed_event_ids") or [] if value}


def _remember_processed_event(record: BuyerIdentityVerification, event_id: str | None) -> None:
    if not event_id:
        return
    metadata = _metadata(record)
    processed = list(dict.fromkeys([*metadata.get("processed_event_ids", []), event_id]))
    metadata["processed_event_ids"] = processed[-100:]
    record.metadata_json = metadata


def _stripe_identity_summary(obj: dict[str, Any], *, event_type: str | None = None, external_provider_called: bool) -> dict[str, Any]:
    last_error = obj.get("last_error") if isinstance(obj.get("last_error"), dict) else {}
    redaction = obj.get("redaction") if isinstance(obj.get("redaction"), dict) else {}
    verified_outputs = obj.get("verified_outputs") if isinstance(obj.get("verified_outputs"), dict) else {}
    return {
        "external_provider_called": external_provider_called,
        "webhook_event_type": event_type,
        "object": obj.get("object"),
        "id": obj.get("id"),
        "status": obj.get("status"),
        "type": obj.get("type"),
        "verification_flow": obj.get("verification_flow"),
        "last_error_code": last_error.get("code"),
        "redaction_status": redaction.get("status"),
        "url_returned_to_buyer": bool(obj.get("url")),
        "client_secret_returned_to_buyer": bool(obj.get("client_secret")),
        "verified_email_output_present": bool(str(verified_outputs.get("email") or "").strip()),
        "verified_phone_output_present": bool(str(verified_outputs.get("phone") or "").strip()),
        "raw_sensitive_payload_stored": False,
    }


def update_identity_verification_status(
    record: BuyerIdentityVerification,
    *,
    status: str,
    reason: str,
    provider_event_id: str | None = None,
    provider_summary: dict[str, Any] | None = None,
    email_verified: bool | None = None,
    phone_verified: bool | None = None,
    verified_email_hash: str | None = None,
    verified_phone_hash: str | None = None,
    last_error_code: str | None = None,
) -> tuple[str, str, bool]:
    previous_status = record.status
    if provider_event_id and provider_event_id in _processed_event_ids(record):
        return previous_status, record.status, False
    now = utc_now()
    changed = previous_status != status
    record.status = status
    record.updated_at = now
    if email_verified is not None:
        record.email_verified = email_verified
    if phone_verified is not None:
        record.phone_verified = phone_verified
    if verified_email_hash:
        record.verified_email_hash = verified_email_hash
    if verified_phone_hash:
        record.verified_phone_hash = verified_phone_hash
    if last_error_code is not None:
        record.last_error_code = last_error_code
    if status == IDENTITY_STATUS_VERIFIED:
        record.verified_at = record.verified_at or now
    if provider_event_id:
        record.last_provider_event_id = provider_event_id
        _remember_processed_event(record, provider_event_id)
    if provider_summary:
        record.provider_payload_summary_json = provider_summary
    history = _status_history(record)
    if changed or provider_event_id:
        history.append(
            {
                "from": previous_status,
                "to": status,
                "reason": reason,
                "provider_event_id": provider_event_id,
                "changed_at": now.isoformat(),
            }
        )
        record.status_history_json = history[-100:]
    return previous_status, status, changed


def identity_gate_summary(
    record: BuyerIdentityVerification | None,
    *,
    consent: BuyerCommunicationConsent | None = None,
    activation: AutopilotActivationRequest | None = None,
    config: StripeIdentityConfig | None = None,
) -> dict[str, Any]:
    config = config or stripe_identity_config()
    identity_status = record.status if record is not None else IDENTITY_STATUS_NOT_STARTED
    email_verified = bool(record and record.email_verified and identity_status == IDENTITY_STATUS_VERIFIED)
    phone_verified = bool(record and record.phone_verified and identity_status == IDENTITY_STATUS_VERIFIED)
    sms_consent_status = consent.status if consent is not None else SMS_CONSENT_NOT_SET
    autopilot_terms_accepted = activation is not None

    blocked_reasons: list[str] = []
    # ID+selfie verification gates the high-risk handoff steps (identity
    # release, deposit, credit, contract), not live outreach. Outreach still
    # requires accepted activation terms and a recorded SMS preference.
    if sms_consent_status not in SMS_CONSENT_DECIDED_STATUSES:
        blocked_reasons.append("Buyer SMS preference must be recorded before live Autopilot outreach.")
    if not autopilot_terms_accepted:
        blocked_reasons.append("Autopilot activation terms must be accepted before live outreach.")
    high_risk_blocked_reasons: list[str] = []
    if config.enabled and identity_status != IDENTITY_STATUS_VERIFIED:
        high_risk_blocked_reasons.append("Stripe Identity verification is required before identity release, deposit, credit, or contract steps.")
    if config.enabled and not email_verified:
        high_risk_blocked_reasons.append("Stripe Identity email verification is required before identity release, deposit, credit, or contract steps.")
    if config.enabled and not phone_verified:
        high_risk_blocked_reasons.append("Stripe Identity phone verification is required before identity release, deposit, credit, or contract steps.")

    return {
        "buyer_identity_verification_id": record.id if record is not None else None,
        "provider": record.provider if record is not None else "stripe_identity",
        "identity_status": identity_status,
        "label": format_identity_status_label(identity_status),
        "stripe_verification_session_id": record.stripe_verification_session_id if record is not None else None,
        "stripe_verification_flow_id": (
            record.stripe_verification_flow_id if record is not None and record.stripe_verification_flow_id else config.verification_flow_id
        ),
        "email_verified": email_verified,
        "phone_verified": phone_verified,
        "sms_consent_status": sms_consent_status,
        "sms_consent_decided": sms_consent_status in SMS_CONSENT_DECIDED_STATUSES,
        "autopilot_terms_accepted": autopilot_terms_accepted,
        "autopilot_activation_allowed": not blocked_reasons,
        "identity_release_allowed": not high_risk_blocked_reasons,
        "high_risk_blocked_reasons": high_risk_blocked_reasons,
        "session_available": config.session_available,
        "stripe_identity_enabled": config.enabled,
        "stripe_runtime_configured": config.runtime_configured,
        "mode": config.mode,
        "last_error_code": record.last_error_code if record is not None else None,
        "verified_at": record.verified_at.isoformat() if record is not None and record.verified_at else None,
        "updated_at": record.updated_at.isoformat() if record is not None and record.updated_at else None,
        "blocked_reasons": blocked_reasons,
    }


def format_identity_status_label(status: str) -> str:
    labels = {
        IDENTITY_STATUS_NOT_STARTED: "Not started",
        IDENTITY_STATUS_REQUIRES_INPUT: "Needs input",
        IDENTITY_STATUS_PROCESSING: "Processing",
        IDENTITY_STATUS_VERIFIED: "Verified",
        IDENTITY_STATUS_CANCELED: "Canceled",
        IDENTITY_STATUS_REDACTED: "Redacted",
    }
    return labels.get(status, status.replace("_", " ").title())


def _stripe_form_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _request_stripe_identity_session(
    *,
    config: StripeIdentityConfig,
    method: str,
    path: str,
    form: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    if not config.secret_key:
        raise RuntimeError("Stripe Identity secret key is not configured")
    encoded = None if form is None else parse.urlencode({key: _stripe_form_value(value) for key, value in form.items()}).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {config.secret_key}",
        "Stripe-Version": config.api_version,
    }
    if encoded is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    stripe_request = request.Request(
        f"https://api.stripe.com{path}",
        data=encoded,
        method=method,
        headers=headers,
    )
    with request.urlopen(stripe_request, timeout=15) as response:
        body = response.read().decode("utf-8")
    payload = json.loads(body)
    if not isinstance(payload, dict):
        raise RuntimeError("Stripe Identity returned an invalid payload")
    return payload


def _create_stripe_identity_session(
    *,
    config: StripeIdentityConfig,
    record: BuyerIdentityVerification,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    return_url: str,
) -> dict[str, Any]:
    if not config.verification_flow_id:
        raise RuntimeError("Stripe Identity verification flow is not configured")
    phone = normalize_sms_phone(getattr(vehicle_request, "buyer_sms_phone", None)) or normalize_sms_phone(getattr(buyer, "phone", None))
    form: dict[str, Any] = {
        "verification_flow": config.verification_flow_id,
        "return_url": return_url,
        "client_reference_id": f"buyer:{buyer.id}:vehicle_request:{vehicle_request.id}",
        "metadata[buyer_identity_verification_id]": record.id,
        "metadata[buyer_id]": buyer.id,
        "metadata[vehicle_request_id]": vehicle_request.id,
        "metadata[purpose]": "autopilot_buy_activation",
    }
    if buyer.email:
        form["provided_details[email]"] = buyer.email
    if phone:
        form["provided_details[phone]"] = phone
    return _request_stripe_identity_session(
        config=config,
        method="POST",
        path="/v1/identity/verification_sessions",
        form=form,
        idempotency_key=record.metadata_json.get("idempotency_key") if isinstance(record.metadata_json, dict) else None,
    )


def _retrieve_stripe_identity_session(*, config: StripeIdentityConfig, session_id: str) -> dict[str, Any]:
    return _request_stripe_identity_session(
        config=config,
        method="GET",
        path=f"/v1/identity/verification_sessions/{parse.quote(session_id)}",
    )


async def create_or_reuse_identity_verification_session(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    return_url: str | None = None,
    activation: AutopilotActivationRequest | None = None,
    config: StripeIdentityConfig | None = None,
) -> dict[str, Any]:
    config = config or stripe_identity_config()
    return_url = return_url or default_identity_return_url(vehicle_request.id, config=config)
    record = await get_identity_verification(db, buyer_id=buyer.id, vehicle_request_id=vehicle_request.id)
    idempotency_key = identity_verification_idempotency_key(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        flow_id=config.verification_flow_id,
    )
    if record is None:
        record = BuyerIdentityVerification(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            provider="stripe_identity",
            status=IDENTITY_STATUS_NOT_STARTED,
            stripe_verification_flow_id=config.verification_flow_id,
            metadata_json={
                "idempotency_key": idempotency_key,
                "required_for_live_outreach": True,
                "raw_sensitive_payload_stored": False,
            },
            provider_payload_summary_json={},
            status_history_json=[],
        )
        db.add(record)
        await db.flush()
    else:
        metadata = _metadata(record)
        metadata.setdefault("idempotency_key", idempotency_key)
        metadata.setdefault("required_for_live_outreach", True)
        metadata["raw_sensitive_payload_stored"] = False
        record.metadata_json = metadata
        record.stripe_verification_flow_id = record.stripe_verification_flow_id or config.verification_flow_id
        record.updated_at = utc_now()

    blocked_reasons: list[str] = []
    if not config.enabled:
        blocked_reasons.append("Stripe Identity gate is disabled.")
    if config.mode == "disabled":
        blocked_reasons.append("Stripe Identity mode is disabled.")
    if config.mode in {"test", "live"} and not config.runtime_configured:
        blocked_reasons.append("Stripe secret key and Identity verification flow ID are required before verification can be created.")
    if record.status == IDENTITY_STATUS_VERIFIED:
        return {
            "record": record,
            "verification_url": None,
            "verification_available": False,
            "external_provider_called": False,
            "blocked_reasons": ["Stripe Identity is already verified."],
            "identity_gate": identity_gate_summary(record, activation=activation, config=config),
        }
    if blocked_reasons:
        return {
            "record": record,
            "verification_url": config.verification_link if config.mode == "disabled" and config.verification_link else None,
            "verification_available": False,
            "external_provider_called": False,
            "blocked_reasons": blocked_reasons,
            "identity_gate": identity_gate_summary(record, activation=activation, config=config),
        }

    if config.mode == "mock":
        mock_session = {
            "object": "identity.verification_session",
            "id": f"vs_mock_autopilot_{record.id}",
            "status": IDENTITY_STATUS_REQUIRES_INPUT,
            "type": "document",
            "verification_flow": config.verification_flow_id,
            "url": f"https://verify.stripe.test/autopilot/mock/{record.id}",
            "client_secret": f"ivs_mock_secret_{record.id}",
        }
        record.stripe_verification_session_id = mock_session["id"]
        record.stripe_verification_flow_id = config.verification_flow_id
        update_identity_verification_status(
            record,
            status=IDENTITY_STATUS_REQUIRES_INPUT,
            reason="mock_identity_session_created",
            provider_summary=_stripe_identity_summary(mock_session, external_provider_called=False),
        )
        return {
            "record": record,
            "verification_url": mock_session["url"],
            "verification_available": True,
            "external_provider_called": False,
            "blocked_reasons": [],
            "identity_gate": identity_gate_summary(record, activation=activation, config=config),
        }

    external_provider_called = False
    if record.stripe_verification_session_id and record.status in IDENTITY_REUSABLE_STATUSES:
        session_payload = _retrieve_stripe_identity_session(
            config=config,
            session_id=record.stripe_verification_session_id,
        )
        reason = "stripe_identity_session_retrieved"
    else:
        session_payload = _create_stripe_identity_session(
            config=config,
            record=record,
            buyer=buyer,
            vehicle_request=vehicle_request,
            return_url=return_url,
        )
        reason = "stripe_identity_session_created"
    external_provider_called = True
    record.stripe_verification_session_id = str(session_payload.get("id") or "") or record.stripe_verification_session_id
    record.stripe_verification_flow_id = str(session_payload.get("verification_flow") or "") or config.verification_flow_id
    update_identity_verification_status(
        record,
        status=str(session_payload.get("status") or IDENTITY_STATUS_REQUIRES_INPUT),
        reason=reason,
        provider_summary=_stripe_identity_summary(session_payload, external_provider_called=True),
    )
    return {
        "record": record,
        "verification_url": str(session_payload.get("url") or "") or None,
        "verification_available": bool(session_payload.get("url")),
        "external_provider_called": external_provider_called,
        "blocked_reasons": [],
        "identity_gate": identity_gate_summary(record, activation=activation, config=config),
    }


def _metadata_dict(obj: dict[str, Any]) -> dict[str, Any]:
    metadata = obj.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


async def _find_identity_record_for_stripe_object(
    db: AsyncSession,
    obj: dict[str, Any],
) -> BuyerIdentityVerification | None:
    metadata = _metadata_dict(obj)
    raw_record_id = metadata.get("buyer_identity_verification_id")
    if raw_record_id is not None:
        try:
            record = await db.get(BuyerIdentityVerification, int(str(raw_record_id)))
        except ValueError:
            record = None
        if record is not None:
            return record
    session_id = str(obj.get("id") or "")
    if not session_id:
        return None
    result = await db.execute(
        select(BuyerIdentityVerification)
        .where(BuyerIdentityVerification.stripe_verification_session_id == session_id)
        .limit(1)
    )
    return result.scalar_one_or_none()


def _identity_status_for_event(event_type: str, obj: dict[str, Any]) -> str | None:
    if event_type == "identity.verification_session.redacted":
        return IDENTITY_STATUS_REDACTED
    if event_type == "identity.verification_session.canceled":
        return IDENTITY_STATUS_CANCELED
    status = str(obj.get("status") or "").strip().lower()
    if status in {
        IDENTITY_STATUS_REQUIRES_INPUT,
        IDENTITY_STATUS_PROCESSING,
        IDENTITY_STATUS_VERIFIED,
        IDENTITY_STATUS_CANCELED,
        IDENTITY_STATUS_REDACTED,
    }:
        return status
    if event_type == "identity.verification_session.verified":
        return IDENTITY_STATUS_VERIFIED
    if event_type == "identity.verification_session.processing":
        return IDENTITY_STATUS_PROCESSING
    if event_type == "identity.verification_session.requires_input":
        return IDENTITY_STATUS_REQUIRES_INPUT
    return None


def _verified_output_evidence(obj: dict[str, Any]) -> tuple[str | None, str | None, bool, bool]:
    verified_outputs = obj.get("verified_outputs") if isinstance(obj.get("verified_outputs"), dict) else {}
    email = str(verified_outputs.get("email") or "").strip()
    phone = str(verified_outputs.get("phone") or "").strip()
    email_hash = normalized_identity_hash(email, kind="email") if email else None
    phone_hash = normalized_identity_hash(phone, kind="phone") if phone else None
    return email_hash, phone_hash, bool(email_hash), bool(phone_hash)


async def refresh_identity_verification_from_stripe(
    db: AsyncSession,
    record: BuyerIdentityVerification,
    *,
    config: StripeIdentityConfig | None = None,
) -> bool:
    config = config or stripe_identity_config()
    if config.mode not in {"test", "live"} or not config.runtime_configured or not record.stripe_verification_session_id:
        return False
    try:
        session_payload = _retrieve_stripe_identity_session(
            config=config,
            session_id=record.stripe_verification_session_id,
        )
    except Exception:
        return False

    status = _identity_status_for_event(
        f"identity.verification_session.{session_payload.get('status')}",
        session_payload,
    )
    if status is None:
        return False

    record.stripe_verification_session_id = str(session_payload.get("id") or "") or record.stripe_verification_session_id
    record.stripe_verification_flow_id = str(session_payload.get("verification_flow") or "") or record.stripe_verification_flow_id
    email_hash, phone_hash, email_verified, phone_verified = _verified_output_evidence(session_payload)
    last_error = session_payload.get("last_error") if isinstance(session_payload.get("last_error"), dict) else {}
    update_identity_verification_status(
        record,
        status=status,
        reason="stripe_identity_session_refreshed",
        provider_summary=_stripe_identity_summary(session_payload, external_provider_called=True),
        email_verified=email_verified if status == IDENTITY_STATUS_VERIFIED else None,
        phone_verified=phone_verified if status == IDENTITY_STATUS_VERIFIED else None,
        verified_email_hash=email_hash,
        verified_phone_hash=phone_hash,
        last_error_code=str(last_error.get("code") or "") or None,
    )
    await db.flush()
    return True


async def apply_stripe_identity_webhook_event(
    db: AsyncSession,
    event: dict[str, Any],
) -> dict[str, Any]:
    event_id = str(event.get("id") or "")
    event_type = str(event.get("type") or "")
    if not event_type.startswith("identity.verification_session."):
        return {"processed": False, "reason": "ignored_event_type", "identity_verification": None, "previous_status": None}
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    obj = data.get("object") if isinstance(data.get("object"), dict) else {}
    if not obj:
        return {"processed": False, "reason": "invalid_event", "identity_verification": None, "previous_status": None}
    record = await _find_identity_record_for_stripe_object(db, obj)
    if record is None:
        return {"processed": False, "reason": "identity_verification_not_found", "identity_verification": None, "previous_status": None}
    if event_id and event_id in _processed_event_ids(record):
        return {
            "processed": True,
            "reason": "duplicate_event",
            "identity_verification": record,
            "previous_status": record.status,
        }

    status = _identity_status_for_event(event_type, obj)
    if status is None:
        return {"processed": False, "reason": "unsupported_event", "identity_verification": record, "previous_status": record.status}

    record.stripe_verification_session_id = str(obj.get("id") or "") or record.stripe_verification_session_id
    record.stripe_verification_flow_id = str(obj.get("verification_flow") or "") or record.stripe_verification_flow_id
    last_error = obj.get("last_error") if isinstance(obj.get("last_error"), dict) else {}
    email_hash, phone_hash, email_verified, phone_verified = _verified_output_evidence(obj)
    previous_status, _new_status, changed = update_identity_verification_status(
        record,
        status=status,
        reason=event_type,
        provider_event_id=event_id,
        provider_summary=_stripe_identity_summary(obj, event_type=event_type, external_provider_called=False),
        email_verified=email_verified if status == IDENTITY_STATUS_VERIFIED else None,
        phone_verified=phone_verified if status == IDENTITY_STATUS_VERIFIED else None,
        verified_email_hash=email_hash,
        verified_phone_hash=phone_hash,
        last_error_code=str(last_error.get("code") or "") or None,
    )
    return {
        "processed": True,
        "reason": "status_changed" if changed else "status_unchanged",
        "identity_verification": record,
        "previous_status": previous_status,
    }


async def upsert_buyer_phone_contact_method(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest | None,
    phone: str,
    verified: bool = False,
    verified_source: str | None = None,
) -> BuyerContactMethod:
    normalized_phone = normalize_sms_phone(phone)
    if not normalized_phone:
        raise ValueError("A valid E.164 phone number is required")
    value_hash = normalized_identity_hash(normalized_phone, kind="phone")
    result = await db.execute(
        select(BuyerContactMethod)
        .where(
            BuyerContactMethod.buyer_id == buyer.id,
            BuyerContactMethod.contact_type == "phone",
            BuyerContactMethod.value_hash == value_hash,
        )
        .limit(1)
    )
    contact = result.scalar_one_or_none()
    now = utc_now()
    if contact is None:
        contact = BuyerContactMethod(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id if vehicle_request is not None else None,
            contact_type="phone",
            value_hash=value_hash,
            value_last4=phone_last4(normalized_phone),
            status="active",
            verified=verified,
            verified_source=verified_source if verified else None,
            verified_at=now if verified else None,
            metadata_json={"raw_phone_stored": False},
        )
        db.add(contact)
        await db.flush()
    else:
        contact.vehicle_request_id = contact.vehicle_request_id or (vehicle_request.id if vehicle_request is not None else None)
        contact.status = "active"
        contact.value_last4 = phone_last4(normalized_phone)
        if verified and not contact.verified:
            contact.verified = True
            contact.verified_source = verified_source
            contact.verified_at = now
        contact.updated_at = now
    return contact


async def record_sms_consent_decision(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    status: str,
    phone: str | None = None,
    source: str | None = None,
    source_path: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> BuyerCommunicationConsent:
    normalized_status = status.strip().lower()
    if normalized_status in {"opt_in", "yes", "true"}:
        normalized_status = SMS_CONSENT_OPTED_IN
    if normalized_status in {"opt_out", "decline", "declined", "no", "false"}:
        normalized_status = SMS_CONSENT_DECLINED
    if normalized_status not in SMS_CONSENT_DECIDED_STATUSES:
        raise ValueError("SMS consent status must be opted_in, declined, or revoked")

    contact: BuyerContactMethod | None = None
    normalized_phone = normalize_sms_phone(phone) if phone else None
    if normalized_status == SMS_CONSENT_OPTED_IN:
        normalized_phone = normalized_phone or normalize_sms_phone(vehicle_request.buyer_sms_phone) or normalize_sms_phone(buyer.phone)
        if not normalized_phone:
            raise ValueError("A valid SMS phone number is required to opt in")
        contact = await upsert_buyer_phone_contact_method(
            db,
            buyer=buyer,
            vehicle_request=vehicle_request,
            phone=normalized_phone,
            verified=False,
        )
    elif normalized_phone:
        contact = await upsert_buyer_phone_contact_method(
            db,
            buyer=buyer,
            vehicle_request=vehicle_request,
            phone=normalized_phone,
            verified=False,
        )

    existing = await get_sms_consent(db, buyer_id=buyer.id, vehicle_request_id=vehicle_request.id)
    now = utc_now()
    if existing is None:
        existing = BuyerCommunicationConsent(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            channel="sms",
            purpose="autopilot_status",
            status=normalized_status,
            consent_text_version=SMS_OPT_IN_TEXT_VERSION,
            consent_text=SMS_OPT_IN_TEXT if normalized_status == SMS_CONSENT_OPTED_IN else None,
        )
        db.add(existing)
        await db.flush()
    existing.contact_method_id = contact.id if contact is not None else existing.contact_method_id
    existing.status = normalized_status
    existing.source = source
    existing.source_path = source_path
    existing.ip_address = ip_address
    existing.user_agent = user_agent
    existing.updated_at = now
    if normalized_status == SMS_CONSENT_OPTED_IN:
        existing.consented_at = now
        existing.declined_at = None
        existing.revoked_at = None
        vehicle_request.sms_opt_in = True
        vehicle_request.buyer_sms_phone = normalized_phone
        vehicle_request.sms_opt_in_text_version = SMS_OPT_IN_TEXT_VERSION
        vehicle_request.sms_opt_in_text = SMS_OPT_IN_TEXT
        vehicle_request.sms_opt_in_timestamp = now
        vehicle_request.sms_opt_in_source_path = source_path
        vehicle_request.sms_opt_in_ip = ip_address
        vehicle_request.sms_opt_in_user_agent = user_agent
        buyer.sms_opt_in = True
        buyer.phone = normalized_phone or buyer.phone
        buyer.sms_opt_in_text_version = SMS_OPT_IN_TEXT_VERSION
        buyer.sms_opt_in_text = SMS_OPT_IN_TEXT
        buyer.sms_opt_in_timestamp = now
        buyer.sms_opt_in_source_path = source_path
        buyer.sms_opt_in_ip = ip_address
        buyer.sms_opt_in_user_agent = user_agent
    elif normalized_status == SMS_CONSENT_DECLINED:
        existing.declined_at = now
        existing.revoked_at = None
        vehicle_request.sms_opt_in = False
    else:
        existing.revoked_at = now
        vehicle_request.sms_opt_in = False
    return existing


async def find_buyer_contact_method_by_phone(
    db: AsyncSession,
    *,
    phone: str | None,
) -> BuyerContactMethod | None:
    normalized_phone = normalize_sms_phone(phone)
    if not normalized_phone:
        return None
    value_hash = normalized_identity_hash(normalized_phone, kind="phone")
    result = await db.execute(
        select(BuyerContactMethod)
        .where(BuyerContactMethod.contact_type == "phone", BuyerContactMethod.value_hash == value_hash)
        .order_by(BuyerContactMethod.updated_at.desc(), BuyerContactMethod.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def record_buyer_sms_message(
    db: AsyncSession,
    *,
    provider_message_id: str | None,
    direction: str,
    from_number: str | None,
    to_number: str | None,
    body_text: str | None,
    status: str,
    failure_code: str | None = None,
    raw_payload_summary: dict[str, Any] | None = None,
) -> SmsMessage:
    contact = await find_buyer_contact_method_by_phone(db, phone=from_number if direction == "inbound" else to_number)
    existing: SmsMessage | None = None
    if provider_message_id:
        result = await db.execute(select(SmsMessage).where(SmsMessage.provider_message_id == provider_message_id).limit(1))
        existing = result.scalar_one_or_none()
    now = utc_now()
    redacted_body = None
    if body_text:
        redacted_body = "[buyer sms received]" if direction == "inbound" else "[buyer sms sent]"
    if existing is None:
        existing = SmsMessage(
            buyer_id=contact.buyer_id if contact is not None else None,
            vehicle_request_id=contact.vehicle_request_id if contact is not None else None,
            contact_method_id=contact.id if contact is not None else None,
            provider="twilio",
            provider_message_id=provider_message_id or None,
            direction=direction,
            channel="sms",
            from_hash=normalized_identity_hash(from_number, kind="phone"),
            from_last4=phone_last4(from_number),
            to_hash=normalized_identity_hash(to_number, kind="phone"),
            to_last4=phone_last4(to_number),
            body_redacted=redacted_body,
            status=status,
            failure_code=failure_code,
            raw_payload_summary_json=raw_payload_summary or {},
            metadata_json={"raw_body_stored": False},
            received_at=now if direction == "inbound" else None,
            sent_at=now if direction == "outbound" else None,
        )
        db.add(existing)
        await db.flush()
    else:
        existing.status = status or existing.status
        existing.failure_code = failure_code or existing.failure_code
        existing.raw_payload_summary_json = raw_payload_summary or existing.raw_payload_summary_json
        existing.updated_at = now
    return existing


__all__ = [
    "IDENTITY_STATUS_VERIFIED",
    "SMS_CONSENT_DECIDED_STATUSES",
    "SMS_CONSENT_DECLINED",
    "SMS_CONSENT_NOT_SET",
    "SMS_CONSENT_OPTED_IN",
    "SMS_CONSENT_REVOKED",
    "StripeIdentityConfig",
    "apply_stripe_identity_webhook_event",
    "create_or_reuse_identity_verification_session",
    "default_identity_return_url",
    "get_autopilot_activation_for_identity_gate",
    "get_identity_verification",
    "get_sms_consent",
    "identity_gate_summary",
    "normalized_identity_hash",
    "phone_last4",
    "record_buyer_sms_message",
    "record_sms_consent_decision",
    "refresh_identity_verification_from_stripe",
    "stripe_identity_config",
    "upsert_buyer_phone_contact_method",
    "verify_stripe_webhook_signature",
]
