from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import hashlib
import hmac
import json
import logging
import os
import time
from typing import Any
from urllib import parse, request

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    AutopilotOutreachRun,
    Buyer,
)
from services.api.internal_records import is_internal_comp_buyer_record


logger = logging.getLogger(__name__)


PAYMENT_STATUS_NOT_STARTED = "not_started"
PAYMENT_STATUS_CHECKOUT_CREATED = "checkout_created"
PAYMENT_STATUS_AUTHORIZED = "authorized"
PAYMENT_STATUS_PAID = "paid"
PAYMENT_STATUS_REFUNDED = "refunded"
PAYMENT_STATUS_CREDIT_ISSUED = "credit_issued"
PAYMENT_STATUS_EXPIRED = "expired"
PAYMENT_STATUS_FAILED = "failed"
PAYMENT_LIVE_ELIGIBLE_STATUSES = frozenset({PAYMENT_STATUS_PAID})
PAYMENT_TERMINAL_BLOCKED_STATUSES = frozenset(
    {PAYMENT_STATUS_REFUNDED, PAYMENT_STATUS_CREDIT_ISSUED, PAYMENT_STATUS_EXPIRED, PAYMENT_STATUS_FAILED}
)
PAYMENT_REVOCATION_STATUSES = frozenset(
    {PAYMENT_STATUS_REFUNDED, PAYMENT_STATUS_CREDIT_ISSUED}
)


def payment_hold_reason(payment: AutopilotActivationPayment | None) -> str | None:
    if payment is None:
        return None
    metadata = payment.metadata_json if isinstance(payment.metadata_json, dict) else {}
    if metadata.get("pilot_contract_payment_review_required"):
        return "pilot_contract_payment_review_required"
    if metadata.get("checkout_expiration_requires_review"):
        return "checkout_expiration_requires_review"
    if payment.refund_credit_eligibility_status == "refund_queued":
        return "pilot_refund_queued"
    return None


def payment_on_hold(payment: AutopilotActivationPayment | None) -> bool:
    return payment_hold_reason(payment) is not None

AUTOPILOT_BETA_POLICY_VERSION = "founding-autopilot-beta-v1"
DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS = 9900
DEFAULT_AUTOPILOT_BETA_CURRENCY = "usd"
STRIPE_API_VERSION = "2026-02-25.clover"
AUTOPILOT_INTERNAL_COMP_PROVIDER = "internal_comp"
AUTOPILOT_INTERNAL_COMP_MODE = "comp"
AUTOPILOT_INTERNAL_COMP_REASON = "provider_canary"
AUTOPILOT_INTERNAL_COMP_REFUND_STATUS = "internal_comp_no_cash_value"

AUTOPILOT_BETA_BUYER_COPY = (
    "Autopilot Beta is live dealer outreach, not a guaranteed quote service.",
    "We only contact dealers after you approve the dealer set and message scope.",
    "Your activation payment keeps the system from being used casually and helps cover live outreach costs.",
    "If no verified dealer response or quote is received within the beta window, OTDZEN will apply the posted refund or credit policy.",
    "Money, credit, title, trade, deposit, contract, and signature steps always require your separate approval.",
)


class AutopilotCompActivationError(ValueError):
    def __init__(self, reason_code: str):
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class AutopilotStripeConfig:
    gate_enabled: bool
    mode: str
    api_version: str
    secret_key: str | None
    webhook_secret: str | None
    price_id: str | None
    amount_cents: int
    currency: str
    refund_window_hours: int
    capture_method: str
    live_outreach_enabled: bool
    global_kill_switch: bool
    internal_canary_enabled: bool
    internal_canary_targets: tuple[str, ...]
    allowed_states: tuple[str, ...]
    allowed_channels: tuple[str, ...]
    channel_live_flags: dict[str, bool]

    @property
    def checkout_runtime_configured(self) -> bool:
        return bool(self.secret_key and self.price_id and self.mode in {"test", "live"})

    @property
    def checkout_available(self) -> bool:
        return self.gate_enabled and (self.mode == "mock" or self.checkout_runtime_configured)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_tuple(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    stripped = raw.strip()
    if stripped.startswith("["):
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, list):
            return tuple(str(item).strip() for item in payload if str(item).strip())
    values = [item.strip() for item in raw.split(",") if item.strip()]
    return tuple(values)


def autopilot_stripe_config() -> AutopilotStripeConfig:
    mode = os.environ.get("OTDZEN_AUTOPILOT_STRIPE_MODE", "disabled").strip().lower() or "disabled"
    if mode not in {"disabled", "mock", "test", "live"}:
        mode = "disabled"
    return AutopilotStripeConfig(
        gate_enabled=_env_bool("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", False),
        mode=mode,
        api_version=os.environ.get("OTDZEN_STRIPE_API_VERSION", STRIPE_API_VERSION).strip() or STRIPE_API_VERSION,
        secret_key=os.environ.get("OTDZEN_STRIPE_SECRET_KEY", "").strip() or None,
        webhook_secret=os.environ.get("OTDZEN_STRIPE_WEBHOOK_SECRET", "").strip() or None,
        price_id=os.environ.get("OTDZEN_STRIPE_AUTOPILOT_PRICE_ID", "").strip() or None,
        amount_cents=_env_int("OTDZEN_AUTOPILOT_BETA_AMOUNT_CENTS", DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS),
        currency=(os.environ.get("OTDZEN_AUTOPILOT_BETA_CURRENCY", DEFAULT_AUTOPILOT_BETA_CURRENCY).strip().lower() or "usd"),
        refund_window_hours=_env_int("OTDZEN_AUTOPILOT_BETA_REFUND_WINDOW_HOURS", 72),
        capture_method=(os.environ.get("OTDZEN_AUTOPILOT_STRIPE_CAPTURE_METHOD", "automatic").strip().lower() or "automatic"),
        live_outreach_enabled=_env_bool("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", False),
        global_kill_switch=_env_bool("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", True),
        internal_canary_enabled=_env_bool("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", False),
        internal_canary_targets=_env_tuple("OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON"),
        allowed_states=_env_tuple("OTDZEN_AUTOPILOT_ALLOWED_STATES"),
        allowed_channels=_env_tuple("OTDZEN_AUTOPILOT_ALLOWED_CHANNELS"),
        channel_live_flags={
            "email": _env_bool("OTDZEN_AUTOPILOT_EMAIL_LIVE", False),
            "webform": _env_bool("OTDZEN_AUTOPILOT_WEBFORM_LIVE", False),
            "sms": _env_bool("OTDZEN_AUTOPILOT_SMS_LIVE", False),
            "chat": _env_bool("OTDZEN_AUTOPILOT_CHAT_LIVE", False),
            "voice": _env_bool("OTDZEN_AUTOPILOT_VOICE_CONTACT_ACQUISITION_LIVE", False),
        },
    )


def autopilot_activation_payment_idempotency_key(
    *,
    activation_request_id: int,
    amount_cents: int,
    currency: str,
    mode: str,
) -> str:
    raw = f"{activation_request_id}:{amount_cents}:{currency.lower()}:{mode}:{AUTOPILOT_BETA_POLICY_VERSION}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"autopilot_activation_payment:{activation_request_id}:{digest}"


async def get_autopilot_activation_payment(
    db: AsyncSession,
    *,
    activation_request_id: int,
) -> AutopilotActivationPayment | None:
    result = await db.execute(
        select(AutopilotActivationPayment)
        .where(AutopilotActivationPayment.activation_request_id == activation_request_id)
        .order_by(AutopilotActivationPayment.created_at.desc(), AutopilotActivationPayment.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def ensure_autopilot_activation_payment(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    config: AutopilotStripeConfig | None = None,
) -> AutopilotActivationPayment:
    config = config or autopilot_stripe_config()
    existing = await get_autopilot_activation_payment(db, activation_request_id=activation.id)
    idempotency_key = autopilot_activation_payment_idempotency_key(
        activation_request_id=activation.id,
        amount_cents=config.amount_cents,
        currency=config.currency,
        mode=config.mode,
    )
    if existing is not None:
        if existing.status == PAYMENT_STATUS_NOT_STARTED:
            existing.mode = config.mode
            existing.amount_cents = config.amount_cents
            existing.currency = config.currency
            existing.beta_policy_version = AUTOPILOT_BETA_POLICY_VERSION
            existing.idempotency_key = existing.idempotency_key or idempotency_key
            existing.updated_at = utc_now()
        return existing

    payment = AutopilotActivationPayment(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation_request_id=activation.id,
        provider="stripe",
        status=PAYMENT_STATUS_NOT_STARTED,
        mode=config.mode,
        amount_cents=config.amount_cents,
        currency=config.currency,
        beta_policy_version=AUTOPILOT_BETA_POLICY_VERSION,
        idempotency_key=idempotency_key,
        provider_payload_summary_json={},
        status_history_json=[],
        metadata_json={
            "processed_event_ids": [],
            "required_for_live_outreach": True,
        },
    )
    db.add(payment)
    await db.flush()
    return payment


def is_internal_comp_activation_payment(
    payment: AutopilotActivationPayment | None,
) -> bool:
    if payment is None:
        return False
    metadata = (
        payment.metadata_json
        if isinstance(payment.metadata_json, dict)
        else {}
    )
    return bool(
        payment.provider == AUTOPILOT_INTERNAL_COMP_PROVIDER
        and payment.mode == AUTOPILOT_INTERNAL_COMP_MODE
        and payment.status == PAYMENT_STATUS_PAID
        and payment.paid_at is not None
        and payment.amount_cents == DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS
        and payment.currency == DEFAULT_AUTOPILOT_BETA_CURRENCY
        and payment.beta_policy_version == AUTOPILOT_BETA_POLICY_VERSION
        and metadata.get("internal_comp_activation") is True
        and metadata.get("internal_buyer_verified") is True
        and metadata.get("revenue_eligible") is False
        and metadata.get("payment_collected") is False
        and metadata.get("cash_value_cents") == 0
        and payment.idempotency_key.startswith("autopilot_internal_comp:")
        and payment.checkout_session_id is None
        and payment.payment_intent_id is None
        and payment.customer_id is None
        and payment.checkout_url is None
        and payment.last_provider_event_id is None
        and payment.refunded_at is None
        and payment.credit_issued_at is None
    )


def _pristine_activation_payment(
    payment: AutopilotActivationPayment,
) -> bool:
    metadata = (
        payment.metadata_json
        if isinstance(payment.metadata_json, dict)
        else {}
    )
    return bool(
        payment.status == PAYMENT_STATUS_NOT_STARTED
        and payment.checkout_session_id is None
        and payment.payment_intent_id is None
        and payment.customer_id is None
        and payment.checkout_url is None
        and payment.last_provider_event_id is None
        and not metadata.get("processed_event_ids")
        and payment.authorized_at is None
        and payment.paid_at is None
        and payment.refunded_at is None
        and payment.credit_issued_at is None
        and payment.expired_at is None
        and payment.failed_at is None
    )


async def issue_internal_comp_autopilot_activation(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    buyer: Buyer,
) -> tuple[AutopilotActivationPayment, bool]:
    if (
        buyer.id != activation.buyer_id
        or buyer.active is not True
        or not is_internal_comp_buyer_record(buyer)
    ):
        raise AutopilotCompActivationError(
            "autopilot_comp_internal_buyer_required"
        )

    payment = await get_autopilot_activation_payment(
        db,
        activation_request_id=activation.id,
    )
    if is_internal_comp_activation_payment(payment):
        assert payment is not None
        return payment, False
    if payment is not None and not _pristine_activation_payment(payment):
        raise AutopilotCompActivationError(
            "autopilot_comp_existing_payment_conflict"
        )

    now = utc_now()
    idempotency_key = (
        f"autopilot_internal_comp:{activation.id}:"
        f"{AUTOPILOT_BETA_POLICY_VERSION}"
    )
    previous_status = (
        payment.status if payment is not None else PAYMENT_STATUS_NOT_STARTED
    )
    if payment is None:
        payment = AutopilotActivationPayment(
            buyer_id=activation.buyer_id,
            vehicle_request_id=activation.vehicle_request_id,
            activation_request_id=activation.id,
            idempotency_key=idempotency_key,
        )
        db.add(payment)

    payment.provider = AUTOPILOT_INTERNAL_COMP_PROVIDER
    payment.status = PAYMENT_STATUS_PAID
    payment.mode = AUTOPILOT_INTERNAL_COMP_MODE
    payment.amount_cents = DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS
    payment.currency = DEFAULT_AUTOPILOT_BETA_CURRENCY
    payment.beta_policy_version = AUTOPILOT_BETA_POLICY_VERSION
    payment.idempotency_key = idempotency_key
    payment.provider_payload_summary_json = {
        "payment_kind": "internal_comp",
        "external_provider_called": False,
        "raw_sensitive_payload_stored": False,
    }
    payment.status_history_json = [
        *(
            payment.status_history_json
            if isinstance(payment.status_history_json, list)
            else []
        ),
        {
            "previous_status": previous_status,
            "status": PAYMENT_STATUS_PAID,
            "source": "operator_internal_comp",
            "reason_code": AUTOPILOT_INTERNAL_COMP_REASON,
            "at": now.isoformat(),
            "external_provider_called": False,
        },
    ]
    payment.metadata_json = {
        "processed_event_ids": [],
        "required_for_live_outreach": True,
        "internal_comp_activation": True,
        "internal_buyer_verified": True,
        "reason_code": AUTOPILOT_INTERNAL_COMP_REASON,
        "revenue_eligible": False,
        "payment_collected": False,
        "cash_value_cents": 0,
    }
    payment.refund_or_credit_window_ends_at = None
    payment.refund_credit_eligibility_status = (
        AUTOPILOT_INTERNAL_COMP_REFUND_STATUS
    )
    payment.refund_credit_basis_json = {
        "internal_comp_activation": True,
        "cash_value_cents": 0,
        "refund_or_credit_not_applicable": True,
    }
    payment.eligibility_checked_at = now
    payment.checkout_created_at = None
    payment.authorized_at = None
    payment.paid_at = now
    payment.refunded_at = None
    payment.credit_issued_at = None
    payment.expired_at = None
    payment.failed_at = None
    payment.updated_at = now
    await db.flush()
    return payment, True


def format_amount_label(amount_cents: int | None, currency: str | None) -> str:
    if amount_cents is None:
        return "Not configured"
    code = (currency or "usd").upper()
    return f"{code} {amount_cents / 100:.2f}"


def payment_gate_summary(
    payment: AutopilotActivationPayment | None,
    *,
    config: AutopilotStripeConfig | None = None,
    engagement_valid: bool = False,
    checkout_session_valid: bool = False,
) -> dict[str, Any]:
    config = config or autopilot_stripe_config()
    status = payment.status if payment is not None else PAYMENT_STATUS_NOT_STARTED
    amount_cents = payment.amount_cents if payment is not None else config.amount_cents
    currency = payment.currency if payment is not None else config.currency
    internal_comp_activation = is_internal_comp_activation_payment(payment)
    review_required = bool(isinstance(payment.metadata_json, dict) and payment.metadata_json.get("pilot_contract_payment_review_required")) if payment is not None else False
    hold_reason = payment_hold_reason(payment)
    held = hold_reason is not None
    eligible = status in PAYMENT_LIVE_ELIGIBLE_STATUSES and not held and (engagement_valid or internal_comp_activation) and (
        payment is None
        or payment.provider != AUTOPILOT_INTERNAL_COMP_PROVIDER
        or internal_comp_activation
    )
    refund_deadline = payment.refund_or_credit_window_ends_at if payment is not None else None
    refund_status = (
        payment.refund_credit_eligibility_status
        if payment is not None and payment.refund_credit_eligibility_status
        else "not_evaluated"
    )
    checkout_available = bool(
        config.checkout_available
        and engagement_valid
        and not held
        and not (payment is not None and _metadata(payment).get("checkout_expiration_requires_review"))
        and payment is not None
        and status not in PAYMENT_LIVE_ELIGIBLE_STATUSES
        and status != PAYMENT_STATUS_AUTHORIZED
        and status not in {PAYMENT_STATUS_REFUNDED, PAYMENT_STATUS_CREDIT_ISSUED}
    )
    if hold_reason == "pilot_contract_payment_review_required" and status == PAYMENT_STATUS_PAID:
        label = "Paid — refund review required"
    elif hold_reason == "checkout_expiration_requires_review":
        label = "Checkout review required"
    elif hold_reason == "pilot_refund_queued" and status == PAYMENT_STATUS_PAID:
        label = "Refund in progress"
    else:
        label = format_payment_status_label(status)
    return {
        "activation_payment_id": payment.id if payment is not None else None,
        "provider": payment.provider if payment is not None else "stripe",
        "status": status,
        "label": label,
        "mode": payment.mode if payment is not None else config.mode,
        "amount_cents": amount_cents,
        "amount_label": format_amount_label(amount_cents, currency),
        "currency": currency,
        "beta_policy_version": payment.beta_policy_version if payment is not None else AUTOPILOT_BETA_POLICY_VERSION,
        "required_for_live_outreach": True,
        "eligible_for_live_outreach": eligible,
        "pilot_contract_payment_review_required": review_required,
        "payment_hold_reason": hold_reason,
        "checkout_expiration_requires_review": bool(payment is not None and _metadata(payment).get("checkout_expiration_requires_review")),
        "internal_comp_activation": internal_comp_activation,
        "revenue_eligible": not internal_comp_activation,
        "payment_collected": bool(
            status == PAYMENT_STATUS_PAID
            and not internal_comp_activation
        ),
        "checkout_available": checkout_available,
        "checkout_url": payment.checkout_url if payment is not None and status == PAYMENT_STATUS_CHECKOUT_CREATED
        and checkout_available and checkout_session_valid else None,
        "refund_or_credit_window_hours": config.refund_window_hours,
        "refund_or_credit_window_ends_at": refund_deadline.isoformat() if refund_deadline else None,
        "refund_credit_eligibility_status": refund_status,
        "refund_credit_basis": (
            payment.refund_credit_basis_json
            if payment is not None and isinstance(payment.refund_credit_basis_json, dict)
            else {}
        ),
        "eligibility_checked_at": (
            payment.eligibility_checked_at.isoformat()
            if payment is not None and payment.eligibility_checked_at
            else None
        ),
        "stripe_gate_enabled": config.gate_enabled,
        "stripe_runtime_configured": config.checkout_runtime_configured,
        "external_provider_called": bool(
            payment is not None
            and isinstance(payment.provider_payload_summary_json, dict)
            and payment.provider_payload_summary_json.get("external_provider_called") is True
        ),
        "updated_at": payment.updated_at.isoformat() if payment is not None and payment.updated_at else None,
        "policy_summary": {
            "program": "Founding Autopilot Beta",
            "buyer_copy": list(AUTOPILOT_BETA_BUYER_COPY),
            "dealer_response_guaranteed": False,
            "buyer_scope_approval_required": True,
            "separate_sensitive_action_approval_required": True,
        },
    }


async def payment_gate_summary_for_db(
    db: AsyncSession, payment: AutopilotActivationPayment | None,
    *, config: AutopilotStripeConfig | None = None,
) -> dict[str, Any]:
    if payment is None:
        return payment_gate_summary(None, config=config)
    from packages.db.models import PilotEngagement
    from services.pilot.contract import contract, digest
    from services.pilot.lifecycle import engagement_contract_blocker, paid_engagement_contract_blocker
    engagement = (await db.execute(select(PilotEngagement).where(
        PilotEngagement.activation_request_id == payment.activation_request_id
    ))).scalar_one_or_none()
    blocker = paid_engagement_contract_blocker if payment.status == PAYMENT_STATUS_PAID else engagement_contract_blocker
    engagement_valid = (blocker(engagement, payment) is None
        and engagement is not None and not engagement.cancelled_at and not engagement.completed_at)
    metadata = _metadata(payment)
    session_valid = bool(engagement_valid and engagement is not None
        and metadata.get("pilot_engagement_id") == engagement.id
        and metadata.get("pilot_contract_sha256") == digest(contract()))
    return payment_gate_summary(payment, config=config, engagement_valid=engagement_valid,
        checkout_session_valid=session_valid)


def format_payment_status_label(status: str) -> str:
    labels = {
        PAYMENT_STATUS_NOT_STARTED: "Not started",
        PAYMENT_STATUS_CHECKOUT_CREATED: "Checkout created",
        PAYMENT_STATUS_AUTHORIZED: "Authorized",
        PAYMENT_STATUS_PAID: "Paid",
        PAYMENT_STATUS_REFUNDED: "Refunded",
        PAYMENT_STATUS_CREDIT_ISSUED: "Credit issued",
        PAYMENT_STATUS_EXPIRED: "Expired",
        PAYMENT_STATUS_FAILED: "Failed",
    }
    return labels.get(status, status.replace("_", " ").title())


def verify_stripe_webhook_signature(
    payload: bytes,
    signature_header: str | None,
    webhook_secret: str,
    *,
    tolerance_seconds: int = 300,
    now: int | None = None,
) -> bool:
    if not signature_header or not webhook_secret:
        return False
    parts: dict[str, list[str]] = {}
    for item in signature_header.split(","):
        key, separator, value = item.partition("=")
        if separator:
            parts.setdefault(key.strip(), []).append(value.strip())
    try:
        timestamp = int(parts.get("t", [""])[0])
    except ValueError:
        return False
    current = int(time.time() if now is None else now)
    if tolerance_seconds > 0 and abs(current - timestamp) > tolerance_seconds:
        return False
    expected = hmac.new(
        webhook_secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + payload,
        hashlib.sha256,
    ).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in parts.get("v1", []))


def _status_history(payment: AutopilotActivationPayment) -> list[dict[str, Any]]:
    return list(payment.status_history_json or []) if isinstance(payment.status_history_json, list) else []


def _metadata(payment: AutopilotActivationPayment) -> dict[str, Any]:
    return dict(payment.metadata_json or {}) if isinstance(payment.metadata_json, dict) else {}


def _processed_event_ids(payment: AutopilotActivationPayment) -> set[str]:
    metadata = _metadata(payment)
    return {str(value) for value in metadata.get("processed_event_ids") or [] if value}


def _remember_processed_event(payment: AutopilotActivationPayment, event_id: str | None) -> None:
    if not event_id:
        return
    metadata = _metadata(payment)
    processed = list(dict.fromkeys([*metadata.get("processed_event_ids", []), event_id]))
    metadata["processed_event_ids"] = processed[-100:]
    payment.metadata_json = metadata


def update_autopilot_activation_payment_status(
    payment: AutopilotActivationPayment,
    *,
    status: str,
    reason: str,
    provider_event_id: str | None = None,
    provider_summary: dict[str, Any] | None = None,
) -> tuple[str, str, bool]:
    previous_status = payment.status
    if provider_event_id and provider_event_id in _processed_event_ids(payment):
        return previous_status, payment.status, False
    now = utc_now()
    transition_allowed = True
    if previous_status in PAYMENT_REVOCATION_STATUSES and status != previous_status:
        transition_allowed = False
    elif previous_status == PAYMENT_STATUS_PAID and status not in {
        PAYMENT_STATUS_PAID,
        *PAYMENT_REVOCATION_STATUSES,
    }:
        transition_allowed = False
    elif (
        previous_status == PAYMENT_STATUS_AUTHORIZED
        and status in {PAYMENT_STATUS_NOT_STARTED, PAYMENT_STATUS_CHECKOUT_CREATED}
    ):
        transition_allowed = False
    elif (
        previous_status == PAYMENT_STATUS_CHECKOUT_CREATED
        and status == PAYMENT_STATUS_NOT_STARTED
    ):
        transition_allowed = False

    if transition_allowed:
        payment.status = status
    resolved_status = payment.status
    changed = previous_status != resolved_status
    payment.updated_at = now
    if resolved_status == PAYMENT_STATUS_CHECKOUT_CREATED:
        payment.checkout_created_at = payment.checkout_created_at or now
    elif resolved_status == PAYMENT_STATUS_AUTHORIZED:
        payment.authorized_at = payment.authorized_at or now
        payment.refund_or_credit_window_ends_at = payment.refund_or_credit_window_ends_at or (
            payment.authorized_at + timedelta(hours=autopilot_stripe_config().refund_window_hours)
        )
    elif resolved_status == PAYMENT_STATUS_PAID:
        payment.paid_at = payment.paid_at or now
        payment.refund_or_credit_window_ends_at = payment.refund_or_credit_window_ends_at or (
            payment.paid_at + timedelta(hours=autopilot_stripe_config().refund_window_hours)
        )
    elif resolved_status == PAYMENT_STATUS_REFUNDED:
        payment.refunded_at = payment.refunded_at or now
    elif resolved_status == PAYMENT_STATUS_CREDIT_ISSUED:
        payment.credit_issued_at = payment.credit_issued_at or now
    elif resolved_status == PAYMENT_STATUS_EXPIRED:
        payment.expired_at = payment.expired_at or now
    elif resolved_status == PAYMENT_STATUS_FAILED:
        payment.failed_at = payment.failed_at or now
    if provider_event_id:
        payment.last_provider_event_id = provider_event_id
        _remember_processed_event(payment, provider_event_id)
    if provider_summary:
        payment.provider_payload_summary_json = provider_summary
    history = _status_history(payment)
    if changed or provider_event_id:
        history.append(
            {
                "from": previous_status,
                "to": resolved_status,
                "requested_status": status,
                "reason": reason,
                "provider_event_id": provider_event_id,
                "transition_allowed": transition_allowed,
                "changed_at": now.isoformat(),
            }
        )
        payment.status_history_json = history[-100:]
    return previous_status, resolved_status, changed


def payment_event_payload(
    payment: AutopilotActivationPayment,
    *,
    previous_status: str | None = None,
    eligible_for_live_outreach: bool | None = None,
) -> dict[str, Any]:
    return {
        "activation_payment_id": payment.id,
        "activation_request_id": payment.activation_request_id,
        "vehicle_request_id": payment.vehicle_request_id,
        "buyer_id": payment.buyer_id,
        "provider": payment.provider,
        "mode": payment.mode,
        "previous_status": previous_status,
        "status": payment.status,
        "amount_cents": payment.amount_cents,
        "currency": payment.currency,
        "beta_policy_version": payment.beta_policy_version,
        "required_for_live_outreach": True,
        "eligible_for_live_outreach": payment.status in PAYMENT_LIVE_ELIGIBLE_STATUSES
        and not payment_on_hold(payment)
        and eligible_for_live_outreach is not False,
        "external_provider_called": bool(
            isinstance(payment.provider_payload_summary_json, dict)
            and payment.provider_payload_summary_json.get("external_provider_called") is True
        ),
        "raw_sensitive_payload_stored": False,
    }


def default_checkout_urls(vehicle_request_id: int) -> tuple[str, str]:
    base = (
        os.environ.get("OTDZEN_AUTOPILOT_STRIPE_RETURN_BASE_URL")
        or os.environ.get("APP_BASE_URL")
        or os.environ.get("NEXT_PUBLIC_SITE_URL")
        or "http://127.0.0.1:3000"
    ).rstrip("/")
    path = f"/app/requests/{vehicle_request_id}"
    return (
        f"{base}{path}?autopilot_payment=success",
        f"{base}{path}?autopilot_payment=cancelled",
    )


def _stripe_session_summary(session: dict[str, Any], *, external_provider_called: bool) -> dict[str, Any]:
    return {
        "external_provider_called": external_provider_called,
        "object": session.get("object"),
        "id": session.get("id"),
        "mode": session.get("mode"),
        "status": session.get("status"),
        "payment_status": session.get("payment_status"),
        "amount_total": session.get("amount_total"),
        "currency": session.get("currency"),
        "payment_intent": _stripe_reference_id(
            session.get("payment_intent"),
            prefix="pi_",
        ),
        "customer": _stripe_reference_id(
            session.get("customer"),
            prefix="cus_",
        ),
        "raw_sensitive_payload_stored": False,
    }


def _stripe_webhook_object_summary(event_type: str, obj: dict[str, Any]) -> dict[str, Any]:
    return {
        "external_provider_called": False,
        "webhook_event_type": event_type,
        "object": obj.get("object"),
        "id": obj.get("id"),
        "status": obj.get("status"),
        "payment_status": obj.get("payment_status"),
        "amount": obj.get("amount"),
        "amount_capturable": obj.get("amount_capturable"),
        "amount_received": obj.get("amount_received"),
        "amount_refunded": obj.get("amount_refunded"),
        "amount_total": obj.get("amount_total"),
        "currency": obj.get("currency"),
        "payment_intent": obj.get("payment_intent"),
        "customer": obj.get("customer"),
        "raw_sensitive_payload_stored": False,
    }


def _stripe_form_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _stripe_reference_id(value: Any, *, prefix: str) -> str | None:
    candidate = value.get("id") if isinstance(value, dict) else value
    if not isinstance(candidate, str):
        return None
    normalized = candidate.strip()
    if (
        not normalized.startswith(prefix)
        or len(normalized) > 255
        or any(character.isspace() for character in normalized)
    ):
        return None
    return normalized


def _validate_stripe_checkout_session_response(
    payload: Any,
    *,
    config: AutopilotStripeConfig,
    payment: AutopilotActivationPayment,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RuntimeError("Stripe checkout returned an invalid payload")

    session_id = _stripe_reference_id(payload.get("id"), prefix="cs_")
    checkout_url = str(payload.get("url") or "").strip()
    try:
        parsed_checkout_url = parse.urlsplit(checkout_url)
        checkout_port = parsed_checkout_url.port
    except ValueError:
        parsed_checkout_url = None
        checkout_port = None
    checkout_host = (
        str(parsed_checkout_url.hostname or "").strip().lower()
        if parsed_checkout_url is not None
        else ""
    )
    stripe_checkout_host = bool(
        checkout_host == "checkout.stripe.com"
        or checkout_host.endswith(".stripe.com")
    )
    safe_checkout_url = bool(
        parsed_checkout_url is not None
        and parsed_checkout_url.scheme.lower() == "https"
        and stripe_checkout_host
        and parsed_checkout_url.username is None
        and parsed_checkout_url.password is None
        and checkout_port in {None, 443}
    )
    expected_livemode = config.mode == "live"
    expected_amount = payment.amount_cents
    expected_currency = str(payment.currency or "").strip().lower()

    if (
        session_id is None
        or not safe_checkout_url
        or str(payload.get("mode") or "").strip() != "payment"
        or not isinstance(payload.get("livemode"), bool)
        or payload.get("livemode") is not expected_livemode
        or expected_amount is None
        or _stripe_int(payload.get("amount_total")) != expected_amount
        or not expected_currency
        or str(payload.get("currency") or "").strip().lower()
        != expected_currency
    ):
        raise RuntimeError(
            "Stripe checkout response did not match the Autopilot activation payment"
        )
    return payload


def _create_stripe_checkout_session(
    *,
    config: AutopilotStripeConfig,
    payment: AutopilotActivationPayment,
    success_url: str,
    cancel_url: str,
    buyer_email: str | None = None,
) -> dict[str, Any]:
    if not config.secret_key or not config.price_id:
        raise RuntimeError("Stripe checkout is not configured")
    form: dict[str, Any] = {
        "mode": "payment",
        "line_items[0][price]": config.price_id,
        "line_items[0][quantity]": "1",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "metadata[activation_payment_id]": payment.id,
        "metadata[activation_request_id]": payment.activation_request_id,
        "metadata[vehicle_request_id]": payment.vehicle_request_id,
        "metadata[buyer_id]": payment.buyer_id,
        "metadata[beta_policy_version]": payment.beta_policy_version,
        "payment_intent_data[metadata][activation_payment_id]": payment.id,
        "payment_intent_data[metadata][activation_request_id]": payment.activation_request_id,
        "payment_intent_data[metadata][vehicle_request_id]": payment.vehicle_request_id,
        "payment_intent_data[metadata][buyer_id]": payment.buyer_id,
        "payment_intent_data[metadata][beta_policy_version]": payment.beta_policy_version,
    }
    if buyer_email:
        form["customer_email"] = buyer_email
    if config.capture_method in {"manual", "automatic"}:
        form["payment_intent_data[capture_method]"] = config.capture_method
    encoded = parse.urlencode({key: _stripe_form_value(value) for key, value in form.items()}).encode("utf-8")
    stripe_request = request.Request(
        "https://api.stripe.com/v1/checkout/sessions",
        data=encoded,
        method="POST",
        headers={
            "Authorization": f"Bearer {config.secret_key}",
            "Stripe-Version": config.api_version,
            "Idempotency-Key": payment.idempotency_key,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with request.urlopen(stripe_request, timeout=15) as response:
        body = response.read().decode("utf-8")
    payload = json.loads(body)
    return _validate_stripe_checkout_session_response(
        payload,
        config=config,
        payment=payment,
    )


def _expire_stripe_checkout_session(config: AutopilotStripeConfig, session_id: str) -> str:
    if not config.secret_key or not session_id.startswith("cs_") or not session_id.replace("_", "").isalnum():
        return "unknown"
    url = f"https://api.stripe.com/v1/checkout/sessions/{parse.quote(session_id, safe='')}"
    headers = {"Authorization": f"Bearer {config.secret_key}", "Stripe-Version": config.api_version}
    stripe_request = request.Request(
        f"{url}/expire",
        data=b"", method="POST",
        headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with request.urlopen(stripe_request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict) and payload.get("object") == "checkout.session" and payload.get("id") == session_id and payload.get("status") == "expired":
            return "expired"
    except Exception as exc:
        logger.warning("Checkout expiry failed for session %s: %s", session_id, type(exc).__name__)
    # Stripe can report an already-expired session as an error. Reconcile the
    # current state before deciding whether the reservation is safe to release.
    try:
        with request.urlopen(request.Request(url, headers=headers, method="GET"), timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict) and payload.get("object") == "checkout.session" and payload.get("id") == session_id:
            return str(payload.get("status") or "unknown")
    except Exception as exc:
        logger.warning("Checkout expiry reconciliation failed for session %s: %s", session_id, type(exc).__name__)
    return "unknown"


async def _invalidate_blocked_checkout(db: AsyncSession, payment: AutopilotActivationPayment, config: AutopilotStripeConfig) -> bool:
    if payment.status != PAYMENT_STATUS_CHECKOUT_CREATED or not payment.checkout_session_id:
        payment.checkout_url = None
        return False
    session_id = payment.checkout_session_id
    provider_status = "expired" if payment.mode == "mock" else "unknown"
    external_provider_called = payment.mode in {"test", "live"} and bool(config.secret_key)
    if payment.mode in {"test", "live"}:
        try:
            provider_status = _expire_stripe_checkout_session(config, session_id)
        except Exception as exc:
            logger.warning("Checkout expiry reconciliation failed for session %s: %s", session_id, type(exc).__name__)
    payment.checkout_url = None
    metadata = _metadata(payment)
    metadata["invalidated_checkout_session_ids"] = list(dict.fromkeys([
        *metadata.get("invalidated_checkout_session_ids", []), session_id,
    ]))[-20:]
    retired_intents = [*metadata.pop("checkout_failed_payment_intent_ids", [])]
    if payment.payment_intent_id:
        retired_intents.append(payment.payment_intent_id)
    if retired_intents:
        metadata["invalidated_payment_intent_ids"] = list(dict.fromkeys([
            *metadata.get("invalidated_payment_intent_ids", []), *retired_intents,
        ]))[-20:]
    if provider_status == "expired":
        metadata.pop("checkout_expiration_requires_review", None)
        metadata.pop("checkout_expiration_review_status", None)
        update_autopilot_activation_payment_status(payment, status=PAYMENT_STATUS_EXPIRED,
            reason="pilot_checkout_contract_blocked")
        await _release_expired_checkout(db, payment, metadata)
    else:
        metadata["checkout_expiration_requires_review"] = True
        if metadata.get("checkout_expiration_review_status") != provider_status:
            from services.api.audit import record_audit_event
            await record_audit_event(db, actor_type="system", actor_id="stripe",
                event_type="autopilot.checkout_expiration_requires_review",
                entity_type="autopilot_activation_payment", entity_id=str(payment.id),
                payload={"buyer_id": payment.buyer_id, "activation_request_id": payment.activation_request_id,
                    "session_id": session_id, "provider_status": provider_status, "external_provider_called": external_provider_called})
        metadata["checkout_expiration_review_status"] = provider_status
        logger.warning("Checkout expiration requires review: payment=%s session=%s status=%s", payment.id, session_id, provider_status)
    payment.metadata_json = metadata
    return external_provider_called


async def _release_expired_checkout(db: AsyncSession, payment: AutopilotActivationPayment,
                                    metadata: dict[str, Any] | None = None) -> None:
    """Retire a conclusively expired session and free its unpaid reservation."""
    session_id = payment.checkout_session_id
    if not session_id:
        return
    metadata = metadata if metadata is not None else _metadata(payment)
    metadata["invalidated_checkout_session_ids"] = list(dict.fromkeys([
        *metadata.get("invalidated_checkout_session_ids", []), session_id,
    ]))[-20:]
    retired_intents = [*metadata.pop("checkout_failed_payment_intent_ids", [])]
    if payment.payment_intent_id:
        retired_intents.append(payment.payment_intent_id)
    if retired_intents:
        metadata["invalidated_payment_intent_ids"] = list(dict.fromkeys([
            *metadata.get("invalidated_payment_intent_ids", []), *retired_intents,
        ]))[-20:]
    payment.idempotency_key = "autopilot_activation_renewal:" + hashlib.sha256(
        f"{payment.id}:{session_id}:{payment.idempotency_key}".encode()
    ).hexdigest()[:32]
    payment.checkout_session_id = None
    payment.payment_intent_id = None
    payment.checkout_url = None
    from packages.db.models import PilotEngagement
    engagement = (await db.execute(select(PilotEngagement).where(
        PilotEngagement.activation_request_id == payment.activation_request_id
    ).with_for_update())).scalar_one_or_none()
    if engagement and engagement.payment_id == payment.id and not engagement.started_at:
        engagement.active_slot = None
        engagement.payment_id = None
        if not engagement.cancelled_at and not engagement.completed_at:
            engagement.status = "awaiting_payment"
    payment.metadata_json = metadata


async def create_autopilot_activation_checkout(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    buyer_email: str | None = None,
    config: AutopilotStripeConfig | None = None,
) -> dict[str, Any]:
    config = config or autopilot_stripe_config()
    # Lock before ensure_payment can update an existing not_started row.
    # Otherwise its autoflush could invert the run -> payment order.
    with db.no_autoflush:
        await db.execute(select(AutopilotOutreachRun.id).where(
            AutopilotOutreachRun.activation_request_id == activation.id
        ).order_by(AutopilotOutreachRun.id).with_for_update())
        await db.execute(select(AutopilotActivationPayment.id).where(
            AutopilotActivationPayment.activation_request_id == activation.id
        ).with_for_update())
    payment = await ensure_autopilot_activation_payment(db, activation=activation, config=config)
    success_url, cancel_url = default_checkout_urls(activation.vehicle_request_id)
    external_provider_called = False
    blocked_reasons: list[str] = []

    from services.pilot.lifecycle import checkout_blockers
    from services.pilot.contract import contract, digest
    prior_metadata = _metadata(payment)
    prior_session_bound = bool(prior_metadata.get("pilot_engagement_id")
        and prior_metadata.get("pilot_contract_sha256") == digest(contract()))
    unchecked_session = bool(payment.status == PAYMENT_STATUS_CHECKOUT_CREATED
        and payment.checkout_session_id and not prior_session_bound)
    blocked_reasons.extend(await checkout_blockers(db, activation.id, payment,
        reserve=(not unchecked_session
            and not prior_metadata.get("checkout_expiration_requires_review")
            and payment.status not in {PAYMENT_STATUS_PAID, PAYMENT_STATUS_AUTHORIZED})))
    if unchecked_session:
        blocked_reasons.append("checkout_session_contract_unchecked")
    if (payment.metadata_json or {}).get("checkout_expiration_requires_review"):
        blocked_reasons.append("checkout_expiration_requires_review")

    if payment.status in PAYMENT_LIVE_ELIGIBLE_STATUSES:
        return {
            "payment": payment,
            "payment_gate": await payment_gate_summary_for_db(db, payment, config=config),
            "checkout_url": None,
            "checkout_available": False,
            "external_provider_called": False,
            "blocked_reasons": ([payment_hold_reason(payment)] if payment_hold_reason(payment) else []),
        }

    if payment.status == PAYMENT_STATUS_AUTHORIZED:
        return {
            "payment": payment,
            "payment_gate": await payment_gate_summary_for_db(db, payment, config=config),
            "checkout_url": None,
            "checkout_available": False,
            "external_provider_called": False,
            "blocked_reasons": [
                "Autopilot activation payment is authorized and awaiting capture."
            ],
        }

    if not config.gate_enabled:
        blocked_reasons.append("Autopilot Stripe gate is disabled.")
    if config.mode == "disabled":
        blocked_reasons.append("Autopilot Stripe mode is disabled.")
    if config.mode in {"test", "live"} and not config.checkout_runtime_configured:
        blocked_reasons.append("Stripe secret key and Autopilot price ID are required before checkout can be created.")
    if blocked_reasons:
        external_provider_called = await _invalidate_blocked_checkout(db, payment, config)
        if (payment.metadata_json or {}).get("checkout_expiration_requires_review"):
            blocked_reasons.append("checkout_expiration_requires_review")
        return {
            "payment": payment,
            "payment_gate": await payment_gate_summary_for_db(db, payment, config=config),
            "checkout_url": None,
            "checkout_available": False,
            "external_provider_called": external_provider_called,
            "blocked_reasons": blocked_reasons,
        }

    if payment.status == PAYMENT_STATUS_CHECKOUT_CREATED and payment.checkout_session_id and payment.checkout_url:
        return {
            "payment": payment,
            "payment_gate": await payment_gate_summary_for_db(db, payment, config=config),
            "checkout_url": payment.checkout_url,
            "checkout_available": True,
            "external_provider_called": False,
            "blocked_reasons": [],
        }

    if config.mode == "mock":
        metadata = _metadata(payment)
        generation = int(metadata.get("mock_checkout_generation") or 0) + 1
        invalidated = set(metadata.get("invalidated_checkout_session_ids") or [])
        while True:
            suffix = f"{payment.id}" if generation == 1 else f"{payment.id}_{generation}"
            if f"cs_mock_autopilot_{suffix}" not in invalidated:
                break
            generation += 1
        metadata["mock_checkout_generation"] = generation
        payment.metadata_json = metadata
        mock_session = {
            "object": "checkout.session",
            "id": f"cs_mock_autopilot_{suffix}",
            "mode": "payment",
            "status": "open",
            "payment_status": "unpaid",
            "amount_total": payment.amount_cents,
            "currency": payment.currency,
            "payment_intent": f"pi_mock_autopilot_{suffix}",
            "customer": None,
        }
        payment.checkout_session_id = mock_session["id"]
        payment.payment_intent_id = mock_session["payment_intent"]
        payment.checkout_url = f"https://checkout.stripe.test/autopilot/mock/{payment.id}"
        previous_status, _new_status, _changed = update_autopilot_activation_payment_status(
            payment,
            status=PAYMENT_STATUS_CHECKOUT_CREATED,
            reason="mock_checkout_created",
            provider_summary=_stripe_session_summary(mock_session, external_provider_called=False),
        )
        return {
            "payment": payment,
            "previous_status": previous_status,
            "payment_gate": await payment_gate_summary_for_db(db, payment, config=config),
            "checkout_url": payment.checkout_url,
            "checkout_available": True,
            "external_provider_called": False,
            "blocked_reasons": [],
        }

    session_payload = _create_stripe_checkout_session(
        config=config,
        payment=payment,
        success_url=success_url,
        cancel_url=cancel_url,
        buyer_email=buyer_email,
    )
    external_provider_called = True
    payment.checkout_session_id = (
        _stripe_reference_id(session_payload.get("id"), prefix="cs_")
        or payment.checkout_session_id
    )
    payment.payment_intent_id = _stripe_reference_id(session_payload.get("payment_intent"), prefix="pi_")
    payment.customer_id = (
        _stripe_reference_id(session_payload.get("customer"), prefix="cus_")
        or payment.customer_id
    )
    payment.checkout_url = str(session_payload.get("url") or "") or payment.checkout_url
    previous_status, _new_status, _changed = update_autopilot_activation_payment_status(
        payment,
        status=PAYMENT_STATUS_CHECKOUT_CREATED,
        reason="stripe_checkout_created",
        provider_summary=_stripe_session_summary(session_payload, external_provider_called=True),
    )
    return {
        "payment": payment,
        "previous_status": previous_status,
        "payment_gate": await payment_gate_summary_for_db(db, payment, config=config),
        "checkout_url": payment.checkout_url,
        "checkout_available": bool(payment.checkout_url),
        "external_provider_called": external_provider_called,
        "blocked_reasons": [],
    }


def _metadata_dict(obj: dict[str, Any]) -> dict[str, Any]:
    metadata = obj.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


async def _find_payment_for_stripe_object(
    db: AsyncSession,
    obj: dict[str, Any],
) -> AutopilotActivationPayment | None:
    metadata = _metadata_dict(obj)
    raw_payment_id = metadata.get("activation_payment_id")
    if raw_payment_id is not None:
        try:
            payment = await db.get(
                AutopilotActivationPayment,
                int(str(raw_payment_id)),
                with_for_update=True,
            )
        except ValueError:
            payment = None
        if payment is not None:
            return payment
    raw_activation_id = metadata.get("activation_request_id")
    if raw_activation_id is not None:
        try:
            result = await db.execute(
                select(AutopilotActivationPayment)
                .where(AutopilotActivationPayment.activation_request_id == int(str(raw_activation_id)))
                .with_for_update()
                .limit(1)
            )
            payment = result.scalar_one_or_none()
        except ValueError:
            payment = None
        if payment is not None:
            return payment
    obj_id = str(obj.get("id") or "")
    payment_intent_id = str(obj.get("payment_intent") or obj_id or "")
    charge_id = str(obj.get("charge") or (obj_id if obj.get("object") == "charge" else "") or "")
    if not obj_id and not payment_intent_id:
        return None
    result = await db.execute(
        select(AutopilotActivationPayment)
        .where(
            or_(
                AutopilotActivationPayment.checkout_session_id == obj_id,
                AutopilotActivationPayment.payment_intent_id == obj_id,
                AutopilotActivationPayment.payment_intent_id == payment_intent_id,
                AutopilotActivationPayment.refund_credit_basis_json[
                    "provider_payment_intent_id"
                ].as_string() == payment_intent_id,
                AutopilotActivationPayment.refund_credit_basis_json[
                    "provider_charge_id"
                ].as_string() == charge_id,
            )
        )
        .with_for_update()
        .limit(1)
    )
    return result.scalar_one_or_none()


def _status_for_stripe_event(event_type: str, obj: dict[str, Any]) -> str | None:
    if event_type == "checkout.session.completed":
        if str(obj.get("payment_status") or "").lower() == "paid":
            return PAYMENT_STATUS_PAID
        return None
    if event_type == "checkout.session.expired":
        return PAYMENT_STATUS_EXPIRED
    if event_type == "payment_intent.amount_capturable_updated":
        return PAYMENT_STATUS_AUTHORIZED
    if event_type == "payment_intent.succeeded":
        return PAYMENT_STATUS_PAID
    if event_type == "payment_intent.payment_failed":
        return PAYMENT_STATUS_FAILED
    if event_type == "payment_intent.canceled":
        return PAYMENT_STATUS_FAILED
    if event_type in {"charge.refunded", "refund.succeeded"} or (
        event_type == "refund.updated" and obj.get("status") == "succeeded"
    ):
        return PAYMENT_STATUS_REFUNDED
    return None


STRIPE_EVENT_OBJECT_TYPES = {
    "checkout.session.completed": "checkout.session",
    "checkout.session.expired": "checkout.session",
    "payment_intent.amount_capturable_updated": "payment_intent",
    "payment_intent.succeeded": "payment_intent",
    "payment_intent.payment_failed": "payment_intent",
    "payment_intent.canceled": "payment_intent",
    "charge.refunded": "charge",
    "refund.succeeded": "refund",
    "refund.updated": "refund",
}


def _stripe_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _validate_stripe_event_scope(
    payment: AutopilotActivationPayment,
    *,
    event: dict[str, Any],
    event_type: str,
    obj: dict[str, Any],
    config: AutopilotStripeConfig,
) -> str | None:
    expected_object_type = STRIPE_EVENT_OBJECT_TYPES.get(event_type)
    if expected_object_type is None:
        return "unsupported_event"
    if str(obj.get("object") or "") != expected_object_type:
        return "object_type_mismatch"

    if config.mode not in {"mock", "test", "live"}:
        return "payment_mode_mismatch"
    livemode = event.get("livemode")
    if not isinstance(livemode, bool) or livemode is not (config.mode == "live"):
        return "livemode_mismatch"
    if payment.mode in {"test", "live"} and payment.mode != config.mode:
        return "payment_mode_mismatch"

    currency = str(obj.get("currency") or "").strip().lower()
    if not currency or currency != str(payment.currency or "").strip().lower():
        return "currency_mismatch"

    expected_amount = payment.amount_cents
    if expected_amount is None:
        return "amount_mismatch"
    amount_field = "amount_total" if expected_object_type == "checkout.session" else "amount"
    amount = _stripe_int(obj.get(amount_field))
    if expected_object_type == "refund":
        if amount != expected_amount:
            return "amount_mismatch"
    elif amount != expected_amount:
        return "amount_mismatch"
    if expected_object_type == "charge":
        amount_refunded = _stripe_int(obj.get("amount_refunded"))
        if amount_refunded != expected_amount:
            return "amount_mismatch"

    metadata = _metadata_dict(obj)
    if expected_object_type in {"checkout.session", "payment_intent"}:
        expected_scope = {
            "activation_payment_id": payment.id,
            "activation_request_id": payment.activation_request_id,
            "vehicle_request_id": payment.vehicle_request_id,
            "buyer_id": payment.buyer_id,
            "beta_policy_version": payment.beta_policy_version,
        }
        if any(
            str(metadata.get(key) or "") != str(expected_value)
            for key, expected_value in expected_scope.items()
        ):
            return "scope_mismatch"

    object_id = str(obj.get("id") or "")
    object_payment_intent_id = str(obj.get("payment_intent") or "")
    if expected_object_type == "checkout.session":
        if payment.checkout_session_id and object_id != payment.checkout_session_id:
            return "scope_mismatch"
        if (
            payment.payment_intent_id
            and object_payment_intent_id
            and object_payment_intent_id != payment.payment_intent_id
        ):
            return "scope_mismatch"
        if str(obj.get("mode") or "") != "payment":
            return "scope_mismatch"
    elif expected_object_type == "payment_intent":
        if payment.payment_intent_id and object_id != payment.payment_intent_id:
            return "scope_mismatch"
    else:
        bound_charge = str((getattr(payment, "refund_credit_basis_json", None) or {}).get("provider_charge_id") or "")
        event_charge = str(obj.get("charge") or (
            object_id if expected_object_type == "charge" else "") or "")
        charge_matches = bool(bound_charge.startswith("ch_") and event_charge == bound_charge)
        if (not payment.payment_intent_id or object_payment_intent_id != payment.payment_intent_id) and not (
                charge_matches and not object_payment_intent_id):
            return "scope_mismatch"

    return None


async def apply_stripe_autopilot_activation_webhook_event(
    db: AsyncSession,
    event: dict[str, Any],
    *,
    config: AutopilotStripeConfig | None = None,
) -> dict[str, Any]:
    config = config or autopilot_stripe_config()
    event_id = str(event.get("id") or "")
    event_type = str(event.get("type") or "")
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    obj = data.get("object") if isinstance(data.get("object"), dict) else {}
    if not event_type or not obj:
        return {"processed": False, "reason": "invalid_event", "payment": None, "previous_status": None}
    payment = await _find_payment_for_stripe_object(db, obj)
    if payment is None:
        return {"processed": False, "reason": "payment_not_found", "payment": None, "previous_status": None}
    if event_id and event_id in _processed_event_ids(payment):
        return {"processed": True, "reason": "duplicate_event", "payment": payment, "previous_status": payment.status}

    validation_failure = _validate_stripe_event_scope(
        payment,
        event=event,
        event_type=event_type,
        obj=obj,
        config=config,
    )
    invalidated_session = (obj.get("object") == "checkout.session" and
        str(obj.get("id") or "") in _metadata(payment).get("invalidated_checkout_session_ids", []))
    invalidated_payment_intent = (str(obj.get("id") or "") in _metadata(payment).get("invalidated_payment_intent_ids", [])
        if obj.get("object") == "payment_intent" else
        bool(obj.get("payment_intent") and str(obj.get("payment_intent")) in
            _metadata(payment).get("invalidated_payment_intent_ids", [])))
    referenced_charge = str(obj.get("charge") or (
        obj.get("id") if obj.get("object") == "charge" else "") or "")
    reviewed_charge = str((payment.refund_credit_basis_json or {}).get(
        "provider_charge_id") or "")
    reviewed_charge_match = bool(reviewed_charge.startswith("ch_")
        and referenced_charge == reviewed_charge)
    if invalidated_session and validation_failure == "scope_mismatch":
        from types import SimpleNamespace
        shadow = SimpleNamespace(**{key: getattr(payment, key) for key in (
            "id", "activation_request_id", "vehicle_request_id", "buyer_id", "beta_policy_version",
            "mode", "currency", "amount_cents",
        )}, checkout_session_id=str(obj.get("id")), payment_intent_id=str(obj.get("payment_intent")))
        validation_failure = _validate_stripe_event_scope(
            shadow, event=event, event_type=event_type, obj=obj, config=config)
    if invalidated_payment_intent and validation_failure == "scope_mismatch":
        from types import SimpleNamespace
        referenced_intent = str(obj.get("id") if obj.get("object") == "payment_intent"
            else obj.get("payment_intent") or "")
        shadow = SimpleNamespace(**{key: getattr(payment, key) for key in (
            "id", "activation_request_id", "vehicle_request_id", "buyer_id", "beta_policy_version",
            "mode", "currency", "amount_cents", "checkout_session_id",
        )}, payment_intent_id=referenced_intent)
        validation_failure = _validate_stripe_event_scope(
            shadow, event=event, event_type=event_type, obj=obj, config=config)
    if (reviewed_charge_match and validation_failure == "scope_mismatch"
            and obj.get("object") in {"charge", "refund"}
            and not obj.get("payment_intent")
            and payment.status == PAYMENT_STATUS_PAID
            and _metadata(payment).get("pilot_contract_payment_review_required")):
        # The signed refund object may omit its nullable PaymentIntent. Its
        # charge was bound to the reviewed intent by a scoped PI webhook.
        validation_failure = None
    if validation_failure is not None:
        from services.pilot.refunds import queue_confirmed_duplicate
        if await queue_confirmed_duplicate(db, payment, event=event, obj=obj, config=config):
            _remember_processed_event(payment, event_id)
            return {"processed": True, "reason": "duplicate_charge_refund_queued", "payment": payment, "previous_status": payment.status}
        return {
            "processed": False,
            "reason": validation_failure,
            "payment": payment,
            "previous_status": payment.status,
        }

    new_status = _status_for_stripe_event(event_type, obj)
    paid_intent = str((obj.get("id") if obj.get("object") == "payment_intent"
        else obj.get("payment_intent")) or "")
    if (new_status == PAYMENT_STATUS_PAID and payment.status == PAYMENT_STATUS_REFUNDED
            and paid_intent.startswith("pi_") and paid_intent == payment.payment_intent_id):
        basis = payment.refund_credit_basis_json if isinstance(payment.refund_credit_basis_json, dict) else {}
        charge = _stripe_reference_id(obj.get("latest_charge"), prefix="ch_")
        if (obj.get("object") == "payment_intent" and charge
                and not basis.get("provider_charge_id")
                and basis.get("provider_payment_intent_id") in {None, paid_intent}):
            payment.refund_credit_basis_json = {**basis,
                "provider_payment_intent_id": paid_intent, "provider_charge_id": charge}
        _remember_processed_event(payment, event_id)
        return {"processed": True, "reason": "refunded_charge_duplicate_ignored",
            "payment": payment, "previous_status": payment.status}

    if obj.get("object") == "checkout.session" and not invalidated_session:
        payment.checkout_session_id = str(obj.get("id") or "") or payment.checkout_session_id
        payment.payment_intent_id = str(obj.get("payment_intent") or "") or payment.payment_intent_id
        payment.customer_id = str(obj.get("customer") or "") or payment.customer_id
    elif obj.get("object") == "payment_intent" and not invalidated_payment_intent:
        payment.payment_intent_id = str(obj.get("id") or "") or payment.payment_intent_id
        payment.customer_id = str(obj.get("customer") or "") or payment.customer_id
    elif obj.get("payment_intent") and not (invalidated_session or invalidated_payment_intent):
        payment.payment_intent_id = str(obj.get("payment_intent") or "") or payment.payment_intent_id

    if new_status == PAYMENT_STATUS_PAID and not (invalidated_session or invalidated_payment_intent):
        charge = _stripe_reference_id(obj.get("latest_charge"), prefix="ch_")
        if charge and paid_intent.startswith("pi_") and paid_intent == payment.payment_intent_id:
            payment.refund_credit_basis_json = {
                **dict(payment.refund_credit_basis_json or {}),
                "provider_payment_intent_id": paid_intent,
                "provider_charge_id": charge,
            }
    referenced_intent = str(obj.get("payment_intent") or (
        (payment.refund_credit_basis_json or {}).get("provider_payment_intent_id")
        if reviewed_charge_match else "") or "")
    reviewed_intent = str((payment.refund_credit_basis_json or {}).get(
        "provider_payment_intent_id") or "")
    if (new_status == PAYMENT_STATUS_REFUNDED
            and obj.get("object") in {"charge", "refund"}
            and payment.status == PAYMENT_STATUS_PAID
            and _metadata(payment).get("pilot_contract_payment_review_required")
            and referenced_intent.startswith("pi_")
            and referenced_intent == reviewed_intent):
        from packages.db.models import PilotEngagement
        engagement = (await db.execute(select(PilotEngagement).where(
            PilotEngagement.activation_request_id == payment.activation_request_id
        ).with_for_update())).scalar_one_or_none()
        from services.pilot.refunds import record_reviewed_refund
        refund_reference = obj.get("id") if obj.get("object") == "refund" else None
        if obj.get("object") == "charge":
            refunds = obj.get("refunds")
            refund_data = refunds.get("data") if isinstance(refunds, dict) else None
            if (isinstance(refund_data, list) and len(refund_data) == 1
                    and isinstance(refund_data[0], dict)
                    and type(refund_data[0].get("amount")) is int
                    and refund_data[0]["amount"] == payment.amount_cents):
                refund_reference = refund_data[0].get("id")
        recording = await record_reviewed_refund(db, payment, engagement,
            provider_payment_intent_id=referenced_intent,
            provider_refund_id=_stripe_reference_id(refund_reference, prefix="re_"))
        if recording.reason == "refund_row_locked":
            # Keep the review marker and event replayable while a worker holds
            # the refund row.
            return {"processed": False, "reason": "reviewed_refund_recording_deferred",
                "payment": payment, "previous_status": payment.status}
        refund = recording.refund
        if recording.reason:
            logger.warning("Reviewed refund row not recorded: payment=%s event=%s reason=%s",
                payment.id, event_id, recording.reason)
        previous_status, _status, changed = update_autopilot_activation_payment_status(
            payment, status=PAYMENT_STATUS_REFUNDED, reason="reviewed_charge_refunded",
            provider_event_id=event_id,
            provider_summary=_stripe_webhook_object_summary(event_type, obj))
        metadata = _metadata(payment)
        metadata.pop("pilot_contract_payment_review_required", None)
        metadata.pop("checkout_expiration_requires_review", None)
        metadata.pop("checkout_expiration_review_status", None)
        payment.metadata_json = metadata
        payment.checkout_url = None
        payment.refund_credit_eligibility_status = "refunded"
        if (engagement and engagement.payment_id == payment.id
                and (engagement.buyer_id, engagement.vehicle_request_id,
                    engagement.activation_request_id) == (payment.buyer_id,
                    payment.vehicle_request_id, payment.activation_request_id)):
            engagement.active_slot = None
            from services.pilot.benefits import synchronize_benefits
            await synchronize_benefits(db, engagement, payment)
        if changed:
            from services.api.audit import record_audit_event
            await record_audit_event(db, actor_type="system", actor_id="stripe",
                event_type="autopilot.activation_payment_reviewed_refund_confirmed",
                entity_type="autopilot_activation_payment", entity_id=str(payment.id),
                payload={"buyer_id": payment.buyer_id,
                    "activation_request_id": payment.activation_request_id,
                    "payment_intent_id": referenced_intent,
                    "pilot_refund_id": refund.id if refund else None,
                    "pilot_refund_recorded": refund is not None,
                    "pilot_refund_recording_reason": recording.reason,
                    "webhook_event_id": event_id,
                    "external_provider_called": False})
        return {"processed": True, "reason": "reviewed_refund_confirmed",
            "payment": payment, "previous_status": previous_status}
    # An inconclusive expire call can be followed by Stripe's definitive
    # expiry event for the same session. It is still invalidated for payment,
    # but its expiry must retire the current reservation.
    if (event_type == "checkout.session.expired" and invalidated_session
            and payment.status == PAYMENT_STATUS_CHECKOUT_CREATED
            and str(obj.get("id") or "") == payment.checkout_session_id
            and _metadata(payment).get("checkout_expiration_requires_review")):
        previous_status, _status, changed = update_autopilot_activation_payment_status(
            payment, status=PAYMENT_STATUS_EXPIRED, reason=event_type,
            provider_event_id=event_id,
            provider_summary=_stripe_webhook_object_summary(event_type, obj))
        metadata = _metadata(payment)
        metadata.pop("checkout_expiration_requires_review", None)
        metadata.pop("checkout_expiration_review_status", None)
        await _release_expired_checkout(db, payment, metadata)
        return {"processed": True, "reason": "status_changed" if changed else "status_recorded",
            "payment": payment, "previous_status": previous_status}
    if (invalidated_session or invalidated_payment_intent) and new_status != PAYMENT_STATUS_PAID:
        _remember_processed_event(payment, event_id)
        return {"processed": True, "reason": "invalidated_event_ignored", "payment": payment,
            "previous_status": payment.status}
    if (new_status == PAYMENT_STATUS_FAILED and payment.status == PAYMENT_STATUS_CHECKOUT_CREATED
            and payment.checkout_session_id and event_type in {"payment_intent.payment_failed", "payment_intent.canceled"}):
        metadata = _metadata(payment)
        failed_intent = str(obj.get("id") or "")
        metadata["checkout_failed_payment_intent_ids"] = list(dict.fromkeys([
            *metadata.get("checkout_failed_payment_intent_ids", []), failed_intent,
        ]))[-20:]
        payment.metadata_json = metadata
        payment.payment_intent_id = None
        _remember_processed_event(payment, event_id)
        payment.last_provider_event_id = event_id or payment.last_provider_event_id
        payment.updated_at = utc_now()
        return {"processed": True, "reason": "checkout_attempt_failed_retry_available", "payment": payment,
            "previous_status": payment.status}
    if new_status is None:
        _remember_processed_event(payment, event_id)
        payment.last_provider_event_id = event_id or payment.last_provider_event_id
        payment.updated_at = utc_now()
        return {"processed": True, "reason": "event_recorded_no_status_change", "payment": payment, "previous_status": payment.status}

    if new_status == PAYMENT_STATUS_PAID:
        if (invalidated_session or invalidated_payment_intent) and payment.status in {PAYMENT_STATUS_PAID, PAYMENT_STATUS_REFUNDED}:
            from services.pilot.refunds import queue_confirmed_duplicate
            if await queue_confirmed_duplicate(db, payment, event=event, obj=obj, config=config):
                _remember_processed_event(payment, event_id)
                return {"processed": True, "reason": "duplicate_charge_refund_queued", "payment": payment,
                    "previous_status": payment.status}
        from packages.db.models import PilotAction, PilotEngagement
        from services.pilot.lifecycle import paid_engagement_contract_blocker, paid_engagement_scope_blocker
        engagement = (await db.execute(select(PilotEngagement).where(
            PilotEngagement.activation_request_id == payment.activation_request_id
        ).with_for_update())).scalar_one_or_none()
        contract_reason = paid_engagement_contract_blocker(engagement, payment)
        candidate_intent = str(obj.get("id") if obj.get("object") == "payment_intent"
            else obj.get("payment_intent") or "")
        if (engagement and engagement.cancelled_at and not engagement.first_outreach_at
                and not contract_reason and candidate_intent.startswith("pi_")
                and (payment.status not in {PAYMENT_STATUS_PAID, PAYMENT_STATUS_REFUNDED}
                    or candidate_intent == payment.payment_intent_id)):
            uncertain_send = (await db.execute(select(PilotAction.id).where(
                PilotAction.engagement_id == engagement.id,
                PilotAction.status.in_(["sending", "unknown"])))).first()
            if not uncertain_send:
                from services.pilot.lifecycle import queue_refund
                previous_status, _status, _changed = update_autopilot_activation_payment_status(
                    payment, status=PAYMENT_STATUS_PAID, reason="cancelled_before_outreach_late_charge",
                    provider_event_id=event_id,
                    provider_summary=_stripe_webhook_object_summary(event_type, obj))
                payment.payment_intent_id = candidate_intent
                payment.checkout_url = None
                metadata = _metadata(payment)
                metadata.pop("checkout_expiration_requires_review", None)
                metadata.pop("checkout_expiration_review_status", None)
                metadata.pop("pilot_contract_payment_review_required", None)
                payment.metadata_json = metadata
                engagement.active_slot = None
                engagement.payment_id = payment.id
                refund = await queue_refund(db, engagement, "cancelled_before_outreach")
                if refund:
                    return {"processed": True, "reason": "cancelled_before_outreach_refund_queued",
                        "payment": payment, "previous_status": previous_status,
                        "refund_queued": True}
        already_valid_paid = (payment.status == PAYMENT_STATUS_PAID
            and not _metadata(payment).get("pilot_contract_payment_review_required")
            and contract_reason is None and not invalidated_session and not invalidated_payment_intent)
        scope_reason = None
        if contract_reason is None and not already_valid_paid and engagement and not engagement.cancelled_at:
            scope_reason = await paid_engagement_scope_blocker(db, engagement, payment)
        review_reason = contract_reason or scope_reason
        if (review_reason or invalidated_session or invalidated_payment_intent) and not already_valid_paid:
            reason = review_reason or ("invalidated_checkout_session" if invalidated_session else "invalidated_payment_intent")
            if _metadata(payment).get("pilot_contract_payment_review_required"):
                latest_charge = _stripe_reference_id(obj.get("latest_charge"), prefix="ch_")
                if (obj.get("object") == "payment_intent" and latest_charge
                        and str(obj.get("id")) == str((payment.refund_credit_basis_json or {}).get(
                            "provider_payment_intent_id"))):
                    payment.refund_credit_basis_json = {
                        **dict(payment.refund_credit_basis_json or {}),
                        "provider_charge_id": latest_charge}
                _remember_processed_event(payment, event_id)
                return {"processed": True, "reason": "refund_review_already_required", "payment": payment,
                    "previous_status": payment.status, "refund_review_required": False}
            previous_status, _status, _changed = update_autopilot_activation_payment_status(
                payment, status=PAYMENT_STATUS_PAID, reason=f"{reason}_refund_review",
                provider_event_id=event_id,
                provider_summary=_stripe_webhook_object_summary(event_type, obj),
            )
            metadata = _metadata(payment)
            metadata["pilot_contract_payment_review_required"] = reason
            payment.metadata_json = metadata
            payment.checkout_url = None
            payment.refund_credit_eligibility_status = "operator_refund_review_required"
            payment.refund_credit_basis_json = {"reason": reason,
                "provider_payment_intent_id": str(obj.get("payment_intent") or obj.get("id") or ""),
                "provider_charge_id": (_stripe_reference_id(obj.get("latest_charge"), prefix="ch_")
                    if obj.get("object") == "payment_intent" else None),
                "operator_refund_review_required": True}
            if engagement and not engagement.started_at:
                engagement.active_slot = None
            return {"processed": True, "reason": f"{reason}_refund_review", "payment": payment,
                "previous_status": previous_status, "refund_review_required": True}

    previous_status, _status, changed = update_autopilot_activation_payment_status(
        payment,
        status=new_status,
        reason=event_type,
        provider_event_id=event_id,
        provider_summary=_stripe_webhook_object_summary(event_type, obj),
    )
    if new_status == PAYMENT_STATUS_EXPIRED and payment.status == PAYMENT_STATUS_EXPIRED:
        await _release_expired_checkout(db, payment)
    if new_status == PAYMENT_STATUS_REFUNDED and payment.status == PAYMENT_STATUS_REFUNDED:
        payment.checkout_url = None
        payment.refund_credit_eligibility_status = "refunded"
        from packages.db.models import PilotEngagement
        engagement = (await db.execute(select(PilotEngagement).where(
            PilotEngagement.activation_request_id == payment.activation_request_id
        ).with_for_update())).scalar_one_or_none()
        if engagement and engagement.payment_id == payment.id:
            engagement.active_slot = None
            from services.pilot.benefits import synchronize_benefits
            await synchronize_benefits(db, engagement, payment)
    return {
        "processed": True,
        "reason": "status_changed" if changed else "status_recorded",
        "payment": payment,
        "previous_status": previous_status,
    }
