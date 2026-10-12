from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import GateStatus, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationPayment,
    AutopilotOutreachRun,
    Buyer,
    BuyerNotificationDelivery,
    BuyerNotificationPreference,
    Conversation,
    Dealer,
    Quote,
    VehicleRequest,
)
from services.ingest.quote_review import request_vehicle_label
from services.messaging.adapter import MessagingAdapter, SendGridSendError, email_adapter
from services.messaging.buyer_notification_templates import (
    render_dealer_reply_notification,
    render_new_quote_notification,
    render_payment_receipt_notification,
    render_pending_approval_notification,
    render_pilot_cancellation_notification,
    render_refund_notification,
    render_report_ready_notification,
    render_run_completion_notification,
)
from services.messaging.models import RenderedTemplate


NOTIFICATION_NEW_QUOTE = "new_quote"
NOTIFICATION_PENDING_APPROVAL = "pending_approval"
NOTIFICATION_RUN_COMPLETION = "run_completion"
NOTIFICATION_PAYMENT_RECEIPT = "payment_receipt"
NOTIFICATION_REFUND = "refund_issued"
NOTIFICATION_CANCELLATION = "pilot_cancelled"
NOTIFICATION_DEALER_REPLY_NO_QUOTE = "dealer_reply_no_quote"
NOTIFICATION_REPORT_READY = "report_ready"
# Transactional types document money/refund state and are not individually
# opt-out; they still respect the global email toggle and provider suppression.
TRANSACTIONAL_NOTIFICATION_TYPES = frozenset(
    {
        NOTIFICATION_PAYMENT_RECEIPT,
        NOTIFICATION_REFUND,
        NOTIFICATION_CANCELLATION,
    }
)
NOTIFICATION_TYPES = frozenset(
    {
        NOTIFICATION_NEW_QUOTE,
        NOTIFICATION_PENDING_APPROVAL,
        NOTIFICATION_RUN_COMPLETION,
        NOTIFICATION_PAYMENT_RECEIPT,
        NOTIFICATION_REFUND,
        NOTIFICATION_CANCELLATION,
        NOTIFICATION_DEALER_REPLY_NO_QUOTE,
        NOTIFICATION_REPORT_READY,
    }
)
TERMINAL_RUN_STATUSES = frozenset({"sent", "partially_sent", "failed"})
MAX_NOTIFICATION_ATTEMPTS = 5
UNSUBSCRIBE_TOKEN_MAX_AGE_SECONDS = 10 * 365 * 24 * 60 * 60
DEV_NOTIFICATION_SECRET = "otdzen-dev-notification-secret-change-me"


@dataclass(frozen=True)
class BuyerNotificationIterationResult:
    claimed: int = 0
    sent: int = 0
    skipped: int = 0
    retried: int = 0
    failed: int = 0

    def to_payload(self) -> dict[str, int]:
        return {
            "claimed": self.claimed,
            "sent": self.sent,
            "skipped": self.skipped,
            "retried": self.retried,
            "failed": self.failed,
        }


def buyer_notification_loop_seconds() -> float:
    raw = os.getenv("OTDZEN_BUYER_NOTIFICATION_LOOP_SECONDS", "60").strip()
    try:
        return max(float(raw), 1.0)
    except ValueError:
        return 60.0


def notification_public_base_url() -> str:
    return (
        os.getenv("EMAIL_BASE_URL", "").strip()
        or os.getenv("APP_BASE_URL", "").strip()
        or os.getenv("NEXT_PUBLIC_SITE_URL", "").strip()
        or "http://127.0.0.1:3000"
    ).rstrip("/")


def _is_production() -> bool:
    environment = (
        os.getenv("OTDZEN_ENV", "").strip().lower()
        or os.getenv("ENVIRONMENT", "").strip().lower()
    )
    return environment in {"prod", "production"} or bool(os.getenv("RENDER"))


def _notification_secret() -> str:
    configured = (
        os.getenv("OTDZEN_NOTIFICATION_UNSUBSCRIBE_SECRET", "").strip()
        or os.getenv("OTDZEN_BUYER_SESSION_SECRET", "").strip()
        or os.getenv("SESSION_COOKIE_SECRET", "").strip()
    )
    if configured:
        return configured
    if _is_production():
        raise RuntimeError(
            "OTDZEN_NOTIFICATION_UNSUBSCRIBE_SECRET is required in production"
        )
    return DEV_NOTIFICATION_SECRET


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(
        (value + "=" * (-len(value) % 4)).encode("ascii")
    )


def create_unsubscribe_token(
    *,
    buyer_id: int,
    token_version: int,
    issued_at: int | None = None,
) -> str:
    now = int(time.time()) if issued_at is None else int(issued_at)
    payload = _b64url_encode(
        json.dumps(
            {
                "buyer_id": int(buyer_id),
                "token_version": int(token_version),
                "scope": "all",
                "iat": now,
                "exp": now + UNSUBSCRIBE_TOKEN_MAX_AGE_SECONDS,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    )
    signature = _b64url_encode(
        hmac.new(
            _notification_secret().encode("utf-8"),
            payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    return f"{payload}.{signature}"


def read_unsubscribe_token(
    token: str,
    *,
    now: int | None = None,
) -> tuple[int, int] | None:
    payload, separator, supplied_signature = (token or "").partition(".")
    if not payload or separator != "." or not supplied_signature:
        return None
    expected_signature = _b64url_encode(
        hmac.new(
            _notification_secret().encode("utf-8"),
            payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(expected_signature, supplied_signature):
        return None
    try:
        decoded = json.loads(_b64url_decode(payload).decode("utf-8"))
        buyer_id = int(decoded["buyer_id"])
        token_version = int(decoded["token_version"])
        expires_at = int(decoded["exp"])
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    effective_now = int(time.time()) if now is None else int(now)
    if (
        buyer_id <= 0
        or token_version <= 0
        or decoded.get("scope") != "all"
        or expires_at < effective_now
    ):
        return None
    return buyer_id, token_version


def unsubscribe_url(
    *,
    buyer_id: int,
    token_version: int,
) -> str:
    token = create_unsubscribe_token(
        buyer_id=buyer_id,
        token_version=token_version,
    )
    return (
        f"{notification_public_base_url()}"
        f"/api/public/notification-unsubscribe?{urlencode({'token': token})}"
    )


async def get_or_create_notification_preference(
    db: AsyncSession,
    *,
    buyer_id: int,
) -> BuyerNotificationPreference:
    result = await db.execute(
        select(BuyerNotificationPreference).where(
            BuyerNotificationPreference.buyer_id == buyer_id
        )
    )
    preference = result.scalar_one_or_none()
    if preference is not None:
        return preference
    preference = BuyerNotificationPreference(buyer_id=buyer_id)
    try:
        async with db.begin_nested():
            db.add(preference)
            await db.flush()
    except IntegrityError:
        result = await db.execute(
            select(BuyerNotificationPreference).where(
                BuyerNotificationPreference.buyer_id == buyer_id
            )
        )
        existing = result.scalar_one_or_none()
        if existing is None:
            raise
        return existing
    return preference


async def unsubscribe_buyer(
    db: AsyncSession,
    *,
    token: str,
) -> BuyerNotificationPreference | None:
    token_payload = read_unsubscribe_token(token)
    if token_payload is None:
        return None
    buyer_id, token_version = token_payload
    preference = await get_or_create_notification_preference(
        db,
        buyer_id=buyer_id,
    )
    if preference.unsubscribe_token_version != token_version:
        return None
    preference.email_enabled = False
    if preference.unsubscribed_at is None:
        preference.unsubscribed_at = utc_now()
    await db.commit()
    return preference


async def enqueue_buyer_notification(
    db: AsyncSession,
    *,
    buyer_id: int,
    notification_type: str,
    source_entity_type: str,
    source_entity_id: int | str,
) -> tuple[BuyerNotificationDelivery, bool]:
    if notification_type not in NOTIFICATION_TYPES:
        raise ValueError(f"Unsupported buyer notification type: {notification_type}")
    source_id = str(source_entity_id)
    query = select(BuyerNotificationDelivery).where(
        BuyerNotificationDelivery.buyer_id == buyer_id,
        BuyerNotificationDelivery.notification_type == notification_type,
        BuyerNotificationDelivery.source_entity_type == source_entity_type,
        BuyerNotificationDelivery.source_entity_id == source_id,
    )
    existing = (await db.execute(query)).scalar_one_or_none()
    if existing is not None:
        return existing, False
    delivery = BuyerNotificationDelivery(
        buyer_id=buyer_id,
        notification_type=notification_type,
        source_entity_type=source_entity_type,
        source_entity_id=source_id,
        status="pending",
        next_attempt_at=utc_now(),
    )
    try:
        async with db.begin_nested():
            db.add(delivery)
            await db.flush()
    except IntegrityError:
        existing = (await db.execute(query)).scalar_one_or_none()
        if existing is None:
            raise
        return existing, False
    return delivery, True


async def enqueue_new_quote_notification(
    db: AsyncSession,
    *,
    quote: Quote,
) -> tuple[BuyerNotificationDelivery, bool]:
    if quote.buyer_id is None:
        raise ValueError("Verified quote is missing buyer scope")
    if _enum_value(quote.status) != QuoteStatus.VERIFIED.value:
        raise ValueError("New quote notifications require a verified quote")
    return await enqueue_buyer_notification(
        db,
        buyer_id=quote.buyer_id,
        notification_type=NOTIFICATION_NEW_QUOTE,
        source_entity_type="quote",
        source_entity_id=quote.id,
    )


async def enqueue_pending_approval_notification(
    db: AsyncSession,
    *,
    approval_gate: ApprovalGate,
) -> tuple[BuyerNotificationDelivery, bool]:
    if approval_gate.buyer_id is None:
        raise ValueError("Approval gate is missing buyer scope")
    if _enum_value(approval_gate.status) != GateStatus.PENDING.value:
        raise ValueError("Approval notification requires a pending gate")
    return await enqueue_buyer_notification(
        db,
        buyer_id=approval_gate.buyer_id,
        notification_type=NOTIFICATION_PENDING_APPROVAL,
        source_entity_type="approval_gate",
        source_entity_id=approval_gate.id,
    )


async def enqueue_run_completion_notification(
    db: AsyncSession,
    *,
    outreach_run: AutopilotOutreachRun,
) -> tuple[BuyerNotificationDelivery, bool]:
    if outreach_run.status not in TERMINAL_RUN_STATUSES:
        raise ValueError("Run completion notification requires a terminal run")
    return await enqueue_buyer_notification(
        db,
        buyer_id=outreach_run.buyer_id,
        notification_type=NOTIFICATION_RUN_COMPLETION,
        source_entity_type="autopilot_outreach_run",
        source_entity_id=outreach_run.id,
    )


async def enqueue_payment_receipt_notification(
    db: AsyncSession,
    *,
    payment: Any,
) -> tuple[BuyerNotificationDelivery, bool]:
    if payment.buyer_id is None:
        raise ValueError("Payment is missing buyer scope")
    from services.billing.autopilot_activation import payment_on_hold
    if payment.status != "paid" or payment_on_hold(payment):
        raise ValueError("Payment receipt requires a settled, unheld payment")
    return await enqueue_buyer_notification(
        db,
        buyer_id=payment.buyer_id,
        notification_type=NOTIFICATION_PAYMENT_RECEIPT,
        source_entity_type="autopilot_activation_payment",
        source_entity_id=payment.id,
    )


async def enqueue_refund_notification(
    db: AsyncSession,
    *,
    refund: Any,
    buyer_id: int | None = None,
) -> tuple[BuyerNotificationDelivery, bool]:
    resolved_buyer_id = buyer_id if buyer_id is not None else getattr(refund, "buyer_id", None)
    if resolved_buyer_id is None:
        payment = await db.get(AutopilotActivationPayment, refund.payment_id)
        resolved_buyer_id = payment.buyer_id if payment is not None else None
    if resolved_buyer_id is None:
        raise ValueError("Refund is missing buyer scope")
    return await enqueue_buyer_notification(
        db,
        buyer_id=resolved_buyer_id,
        notification_type=NOTIFICATION_REFUND,
        source_entity_type="pilot_refund",
        source_entity_id=refund.id,
    )


async def enqueue_pilot_cancellation_notification(
    db: AsyncSession,
    *,
    engagement: Any,
) -> tuple[BuyerNotificationDelivery, bool]:
    if engagement.buyer_id is None:
        raise ValueError("Engagement is missing buyer scope")
    return await enqueue_buyer_notification(
        db,
        buyer_id=engagement.buyer_id,
        notification_type=NOTIFICATION_CANCELLATION,
        source_entity_type="pilot_engagement",
        source_entity_id=engagement.id,
    )


async def enqueue_dealer_reply_notification(
    db: AsyncSession,
    *,
    message: Any,
) -> tuple[BuyerNotificationDelivery, bool]:
    if message.buyer_id is None:
        raise ValueError("Message is missing buyer scope")
    return await enqueue_buyer_notification(
        db,
        buyer_id=message.buyer_id,
        notification_type=NOTIFICATION_DEALER_REPLY_NO_QUOTE,
        source_entity_type="message",
        source_entity_id=message.id,
    )


async def enqueue_report_ready_notification(
    db: AsyncSession,
    *,
    report: Any,
) -> tuple[BuyerNotificationDelivery, bool]:
    if report.buyer_id is None:
        raise ValueError("Report is missing buyer scope")
    return await enqueue_buyer_notification(
        db,
        buyer_id=report.buyer_id,
        notification_type=NOTIFICATION_REPORT_READY,
        source_entity_type="pilot_report",
        source_entity_id=report.id,
    )


async def run_buyer_notification_iteration(
    db: AsyncSession,
    *,
    adapter: MessagingAdapter = email_adapter,
    max_deliveries: int = 20,
) -> BuyerNotificationIterationResult:
    # Fail before claiming any work. Deployment repairs must not consume retries.
    _notification_secret()
    if os.getenv("OTDZEN_BUYER_NOTIFICATIONS_PAUSED", "false").lower() == "true":
        return BuyerNotificationIterationResult()
    now = utc_now()
    stale_claim = now - timedelta(minutes=15)
    stale_result = await db.execute(
        select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.status == "sending",
            BuyerNotificationDelivery.claimed_at <= stale_claim,
        )
    )
    for stale in stale_result.scalars().all():
        # A crash after provider acceptance is indistinguishable from a lost send.
        stale.status = "failed"
        stale.next_attempt_at = None
        stale.failure_code = "uncertain_send_requires_reconciliation"
    await db.flush()

    # Old queue entries must not suddenly escape after a configuration repair.
    await db.execute(
        update(BuyerNotificationDelivery)
        .where(
            BuyerNotificationDelivery.status == "pending",
            BuyerNotificationDelivery.created_at < now - timedelta(hours=24),
        )
        .values(status="failed", next_attempt_at=None,
                failure_code="stale_notification_requires_review")
    )
    await db.commit()

    due_result = await db.execute(
        select(BuyerNotificationDelivery)
        .where(
            BuyerNotificationDelivery.status == "pending",
            or_(
                BuyerNotificationDelivery.next_attempt_at.is_(None),
                BuyerNotificationDelivery.next_attempt_at <= now,
            ),
        )
        .order_by(
            BuyerNotificationDelivery.next_attempt_at.asc(),
            BuyerNotificationDelivery.id.asc(),
        )
        .limit(max(max_deliveries, 1))
        .with_for_update(skip_locked=True)
    )
    due_ids = [delivery.id for delivery in due_result.scalars().all()]
    result = BuyerNotificationIterationResult()
    for delivery_id in due_ids:
        # Re-lock every claim: committing a preceding send releases batch locks.
        delivery = (await db.execute(
            select(BuyerNotificationDelivery)
            .where(BuyerNotificationDelivery.id == delivery_id,
                   BuyerNotificationDelivery.status == "pending")
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )).scalar_one_or_none()
        if delivery is None or delivery.status != "pending":
            continue
        delivery.status = "sending"
        delivery.claimed_at = utc_now()
        delivery.last_attempt_at = delivery.claimed_at
        delivery.attempt_count += 1
        await db.commit()
        outcome = await _deliver_claimed_notification(
            db,
            delivery=delivery,
            adapter=adapter,
        )
        result = BuyerNotificationIterationResult(
            claimed=result.claimed + 1,
            sent=result.sent + int(outcome == "sent"),
            skipped=result.skipped + int(outcome == "skipped"),
            retried=result.retried + int(outcome == "retried"),
            failed=result.failed + int(outcome == "failed"),
        )
    return result


async def _deliver_claimed_notification(
    db: AsyncSession,
    *,
    delivery: BuyerNotificationDelivery,
    adapter: MessagingAdapter,
) -> str:
    buyer = await db.get(Buyer, delivery.buyer_id)
    if buyer is None or not _valid_email(buyer.email):
        return await _skip_delivery(db, delivery, "buyer_email_unavailable")
    preference = await get_or_create_notification_preference(
        db,
        buyer_id=delivery.buyer_id,
    )
    if not _preference_allows(preference, delivery.notification_type):
        return await _skip_delivery(db, delivery, "buyer_unsubscribed")

    preference_url = unsubscribe_url(
        buyer_id=buyer.id,
        token_version=preference.unsubscribe_token_version,
    )
    try:
        rendered = await _render_delivery(
            db,
            delivery=delivery,
            buyer=buyer,
            preference_url=preference_url,
        )
    except LookupError:
        return await _skip_delivery(db, delivery, "source_unavailable")
    except ValueError:
        return await _skip_delivery(db, delivery, "source_not_actionable")

    delivery.template_name = rendered.template_name
    delivery.template_version = rendered.template_version
    try:
        send_result = await adapter.send_simple_email(
            to_address=buyer.email.strip(),
            subject=rendered.subject,
            body_text=rendered.body_text,
            body_html=rendered.body_html,
            headers={
                "List-Unsubscribe": f"<{preference_url}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
                "X-OTDZEN-Notification-ID": str(delivery.id),
                "X-OTDZEN-Notification-Type": delivery.notification_type,
            },
        )
    except SendGridSendError as exc:
        if exc.transient:
            # Connection/timeout and 429/5xx responses are retryable; the
            # delivery returns to pending with exponential backoff.
            return await _retry_or_fail_delivery(db, delivery)
        delivery.status = "failed"
        delivery.claimed_at = None
        delivery.next_attempt_at = None
        delivery.failure_code = "provider_rejected_send"
        await db.commit()
        return "failed"
    except Exception:
        # Adapters that do not surface retryability stay conservative: an
        # ambiguous result is never retried automatically.
        delivery.status = "failed"
        delivery.claimed_at = None
        delivery.next_attempt_at = None
        delivery.failure_code = "uncertain_send_requires_reconciliation"
        await db.commit()
        return "failed"

    delivery.status = "sent"
    delivery.sent_at = utc_now()
    delivery.claimed_at = None
    delivery.next_attempt_at = None
    delivery.failure_code = None
    delivery.provider = _safe_provider_name(send_result.provider)
    if send_result.provider_message_id:
        delivery.provider_message_id_sha256 = hashlib.sha256(
            send_result.provider_message_id.encode("utf-8")
        ).hexdigest()
    await db.commit()
    return "sent"


async def _pilot_notice_payment_ready(db: AsyncSession, activation_request_id: int,
                                      *, allow_contract_refund: bool = False) -> bool:
    """A completed pilot outcome remains deliverable after its own automatic refund."""
    from packages.db.models import PilotEngagement, PilotRefund
    from services.billing.autopilot_activation import (
        is_internal_comp_activation_payment, payment_on_hold)

    engagement = (await db.execute(select(PilotEngagement).where(
        PilotEngagement.activation_request_id == activation_request_id
    ))).scalar_one_or_none()
    if engagement is None:
        return True  # Earlier Autopilot runs did not use a pilot engagement.
    payment = (await db.execute(select(AutopilotActivationPayment).where(
        AutopilotActivationPayment.activation_request_id == activation_request_id
    ))).scalar_one_or_none()
    paid_charge = bool(payment and payment.buyer_id == engagement.buyer_id
        and payment.vehicle_request_id == engagement.vehicle_request_id
        and payment.paid_at and payment.amount_cents == engagement.contract_snapshot["price_cents"]
        and payment.currency == "usd" and payment.credit_issued_at is None
        and ((payment.provider == "stripe" and str(payment.payment_intent_id or "").startswith("pi_"))
             or is_internal_comp_activation_payment(payment)))
    if not paid_charge:
        return False
    metadata = payment.metadata_json if isinstance(payment.metadata_json, dict) else {}
    if metadata.get("pilot_contract_payment_review_required") or metadata.get("checkout_expiration_requires_review"):
        return False
    if payment.status == "paid" and payment.refunded_at is None and not payment_on_hold(payment):
        return True
    if not allow_contract_refund or not engagement.completed_at or engagement.payment_id != payment.id:
        return False
    if payment.status not in {"paid", "refunded"}:
        return False
    refunds = (await db.execute(select(PilotRefund).where(
        PilotRefund.engagement_id == engagement.id, PilotRefund.payment_id == payment.id
    ))).scalars().all()
    automatic = set(engagement.contract_snapshot.get("automatic_refunds") or [])
    return any(refund.reason in automatic and (
        refund.reason == engagement.completion_reason
        or refund.reason == "cancelled_before_outreach" and engagement.cancelled_at
    ) for refund in refunds)


async def _render_delivery(
    db: AsyncSession,
    *,
    delivery: BuyerNotificationDelivery,
    buyer: Buyer,
    preference_url: str,
) -> RenderedTemplate:
    buyer_name = (buyer.legal_name or "").strip().split(" ", 1)[0] or "there"
    source_id = _integer_source_id(delivery.source_entity_id)
    if delivery.notification_type == NOTIFICATION_NEW_QUOTE:
        quote = await db.get(Quote, source_id)
        if quote is None or quote.buyer_id != buyer.id:
            raise LookupError("quote unavailable")
        if _enum_value(quote.status) != QuoteStatus.VERIFIED.value:
            raise ValueError("quote no longer verified")
        if quote.autopilot_outreach_run_id is not None:
            run = await db.get(AutopilotOutreachRun, quote.autopilot_outreach_run_id)
            if run is None or not await _pilot_notice_payment_ready(db, run.activation_request_id):
                raise ValueError("pilot payment is not available for a quote notice")
        vehicle_request = (
            await db.get(VehicleRequest, quote.vehicle_request_id)
            if quote.vehicle_request_id is not None
            else None
        )
        dealer = (
            await db.get(Dealer, quote.dealer_id)
            if quote.dealer_id is not None
            else None
        )
        return render_new_quote_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            dealer_name=(dealer.rooftop_name if dealer else None)
            or "Dealer quote",
            out_the_door_total=_money(quote.clean_out_the_door_total or quote.out_the_door_total),
            request_url=_request_url(quote.vehicle_request_id),
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_PENDING_APPROVAL:
        gate = await db.get(ApprovalGate, source_id)
        if gate is None or gate.buyer_id != buyer.id:
            raise LookupError("approval unavailable")
        if _enum_value(gate.status) != GateStatus.PENDING.value:
            raise ValueError("approval is no longer pending")
        pilot_run_id = (gate.metadata_json or {}).get("outreach_run_id")
        if pilot_run_id is not None:
            run = await db.get(AutopilotOutreachRun, pilot_run_id)
            if run is None or not await _pilot_notice_payment_ready(db, run.activation_request_id):
                raise ValueError("pilot payment is not available for an approval notice")
        vehicle_request = (
            await db.get(VehicleRequest, gate.vehicle_request_id)
            if gate.vehicle_request_id is not None
            else None
        )
        return render_pending_approval_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            approval_summary=(gate.summary or "Buyer decision required").strip(),
            approval_url=f"{notification_public_base_url()}/app/approvals",
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_RUN_COMPLETION:
        if delivery.source_entity_type == "pilot_report":
            from packages.db.pilot_models import PilotReport, PilotEngagement
            report = await db.get(PilotReport, source_id)
            if not report or report.buyer_id != buyer.id:
                raise LookupError("report unavailable")
            engagement = await db.get(PilotEngagement, report.engagement_id)
            if not engagement or engagement.buyer_id != buyer.id:
                raise LookupError("engagement unavailable")
            if not await _pilot_notice_payment_ready(db, engagement.activation_request_id,
                                                     allow_contract_refund=True):
                raise ValueError("pilot payment is not available for a completion notice")
            vehicle_request = await db.get(VehicleRequest, engagement.vehicle_request_id)
            return render_run_completion_notification(
                buyer_name=buyer_name, vehicle_label=request_vehicle_label(vehicle_request),
                run_status="sent", sent_count=sum(a["status"] == "sent" and a["kind"] == "kickoff" for a in report.snapshot["actions"]),
                request_url=f"{notification_public_base_url()}/app/pilot/{engagement.id}", preference_url=preference_url,
            )
        run = await db.get(AutopilotOutreachRun, source_id)
        if run is None or run.buyer_id != buyer.id:
            raise LookupError("run unavailable")
        if run.status not in TERMINAL_RUN_STATUSES:
            raise ValueError("run is not complete")
        if not await _pilot_notice_payment_ready(db, run.activation_request_id,
                                                 allow_contract_refund=True):
            raise ValueError("pilot payment is not available for a completion notice")
        vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
        side_effects = dict(run.side_effect_counts_json or {})
        return render_run_completion_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            run_status=run.status,
            sent_count=max(int(side_effects.get("dispatches_sent") or 0), 0),
            request_url=_request_url(run.vehicle_request_id),
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_PAYMENT_RECEIPT:
        from services.billing.autopilot_activation import payment_on_hold
        payment = await db.get(AutopilotActivationPayment, source_id)
        if payment is None or payment.buyer_id != buyer.id:
            raise LookupError("payment unavailable")
        if payment.status != "paid" or payment_on_hold(payment):
            raise ValueError("payment is not settled for a receipt")
        vehicle_request = await db.get(VehicleRequest, payment.vehicle_request_id)
        return render_payment_receipt_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            amount=_money(payment.amount_cents / 100 if payment.amount_cents is not None else None),
            request_url=_request_url(payment.vehicle_request_id),
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_REFUND:
        from packages.db.pilot_models import PilotRefund
        refund = await db.get(PilotRefund, source_id)
        refund_payment = (
            await db.get(AutopilotActivationPayment, refund.payment_id)
            if refund is not None
            else None
        )
        if refund is None or refund_payment is None or refund_payment.buyer_id != buyer.id:
            raise LookupError("refund unavailable")
        if refund.status not in {"succeeded", "confirmed"}:
            raise ValueError("refund is not confirmed")
        return render_refund_notification(
            buyer_name=buyer_name,
            amount=_money(refund.amount_cents / 100 if refund.amount_cents is not None else None),
            reason=str(refund.reason or "pilot_refund").replace("_", " "),
            request_url=f"{notification_public_base_url()}/app/account",
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_CANCELLATION:
        from packages.db.models import PilotEngagement
        engagement = await db.get(PilotEngagement, source_id)
        if engagement is None or engagement.buyer_id != buyer.id:
            raise LookupError("engagement unavailable")
        if engagement.cancelled_at is None:
            raise ValueError("engagement is not cancelled")
        vehicle_request = await db.get(VehicleRequest, engagement.vehicle_request_id)
        return render_pilot_cancellation_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            request_url=_request_url(engagement.vehicle_request_id),
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_DEALER_REPLY_NO_QUOTE:
        from packages.db.models import Message
        message = await db.get(Message, source_id)
        if message is None or message.buyer_id != buyer.id:
            raise LookupError("message unavailable")
        conversation = await db.get(Conversation, message.conversation_id)
        vehicle_request = (
            await db.get(VehicleRequest, conversation.vehicle_request_id)
            if conversation is not None
            else None
        )
        dealer = await db.get(Dealer, conversation.dealer_id) if conversation is not None else None
        return render_dealer_reply_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            dealer_name=(dealer.rooftop_name if dealer else None) or "A dealer",
            request_url=_request_url(
                conversation.vehicle_request_id if conversation is not None else None
            ),
            preference_url=preference_url,
        )
    if delivery.notification_type == NOTIFICATION_REPORT_READY:
        from packages.db.pilot_models import PilotReport
        from packages.db.models import PilotEngagement
        report = await db.get(PilotReport, source_id)
        if report is None or report.buyer_id != buyer.id:
            raise LookupError("report unavailable")
        engagement = await db.get(PilotEngagement, report.engagement_id)
        if engagement is None or engagement.buyer_id != buyer.id:
            raise LookupError("engagement unavailable")
        if not await _pilot_notice_payment_ready(db, engagement.activation_request_id,
                                                 allow_contract_refund=True):
            raise ValueError("pilot payment is not available for a report notice")
        vehicle_request = await db.get(VehicleRequest, engagement.vehicle_request_id)
        return render_report_ready_notification(
            buyer_name=buyer_name,
            vehicle_label=request_vehicle_label(vehicle_request),
            report_url=f"{notification_public_base_url()}/app/pilot/{engagement.id}",
            preference_url=preference_url,
        )
    raise ValueError("unsupported notification type")


async def _skip_delivery(
    db: AsyncSession,
    delivery: BuyerNotificationDelivery,
    reason: str,
) -> str:
    delivery.status = "skipped"
    delivery.skipped_at = utc_now()
    delivery.claimed_at = None
    delivery.next_attempt_at = None
    delivery.failure_code = reason
    await db.commit()
    return "skipped"


async def _retry_or_fail_delivery(
    db: AsyncSession,
    delivery: BuyerNotificationDelivery,
) -> str:
    delivery.claimed_at = None
    delivery.failure_code = "provider_send_failed"
    if delivery.attempt_count >= MAX_NOTIFICATION_ATTEMPTS:
        delivery.status = "failed"
        delivery.next_attempt_at = None
        outcome = "failed"
    else:
        delivery.status = "pending"
        delay_minutes = min(2 ** max(delivery.attempt_count - 1, 0), 60)
        delivery.next_attempt_at = utc_now() + timedelta(minutes=delay_minutes)
        outcome = "retried"
    await db.commit()
    return outcome


def _preference_allows(
    preference: BuyerNotificationPreference,
    notification_type: str,
) -> bool:
    if not preference.email_enabled or preference.email_suppressed_at is not None:
        return False
    if notification_type in TRANSACTIONAL_NOTIFICATION_TYPES:
        return True
    return {
        NOTIFICATION_NEW_QUOTE: preference.new_quote_enabled,
        NOTIFICATION_PENDING_APPROVAL: preference.pending_approval_enabled,
        NOTIFICATION_RUN_COMPLETION: preference.run_completion_enabled,
        NOTIFICATION_DEALER_REPLY_NO_QUOTE: preference.dealer_reply_enabled,
        NOTIFICATION_REPORT_READY: preference.report_ready_enabled,
    }.get(notification_type, False)


async def suppress_buyer_email_for_delivery_event(
    db: AsyncSession,
    *,
    buyer_email: str | None,
    reason: str,
) -> bool:
    """Mark a buyer's notification email suppressed after a provider
    bounce/complaint event. Returns True when a preference was updated."""
    normalized = (buyer_email or "").strip().lower()
    if not normalized or "@" not in normalized:
        return False
    buyer = (
        await db.execute(select(Buyer).where(Buyer.email == normalized).limit(1))
    ).scalar_one_or_none()
    if buyer is None:
        return False
    preference = await get_or_create_notification_preference(db, buyer_id=buyer.id)
    if preference.email_suppressed_at is None:
        preference.email_suppressed_at = utc_now()
        preference.email_suppression_reason = reason[:120]
    await db.flush()
    return True


def _request_url(vehicle_request_id: int | None) -> str:
    if vehicle_request_id is None:
        return f"{notification_public_base_url()}/app"
    return (
        f"{notification_public_base_url()}/app/requests/"
        f"{int(vehicle_request_id)}"
    )


def _integer_source_id(value: str) -> int:
    try:
        source_id = int(value)
    except (TypeError, ValueError) as exc:
        raise LookupError("invalid source id") from exc
    if source_id <= 0:
        raise LookupError("invalid source id")
    return source_id


def _valid_email(value: str | None) -> bool:
    normalized = (value or "").strip()
    return bool(normalized and "@" in normalized and "\n" not in normalized)


def _safe_provider_name(value: str | None) -> str:
    normalized = "".join(
        character
        for character in (value or "").strip().lower()
        if character.isalnum() or character in {"_", "-"}
    )
    return normalized[:64] or "unknown"


def _money(value: float | None) -> str:
    if value is None:
        return "See quote details"
    return f"${float(value):,.2f}"


def _enum_value(value: Any) -> str:
    return str(getattr(value, "value", value))


__all__ = [
    "BuyerNotificationIterationResult",
    "NOTIFICATION_NEW_QUOTE",
    "NOTIFICATION_PENDING_APPROVAL",
    "NOTIFICATION_RUN_COMPLETION",
    "NOTIFICATION_PAYMENT_RECEIPT",
    "NOTIFICATION_REFUND",
    "NOTIFICATION_CANCELLATION",
    "NOTIFICATION_DEALER_REPLY_NO_QUOTE",
    "NOTIFICATION_REPORT_READY",
    "buyer_notification_loop_seconds",
    "create_unsubscribe_token",
    "enqueue_buyer_notification",
    "enqueue_dealer_reply_notification",
    "enqueue_new_quote_notification",
    "enqueue_payment_receipt_notification",
    "enqueue_pending_approval_notification",
    "enqueue_pilot_cancellation_notification",
    "enqueue_refund_notification",
    "enqueue_report_ready_notification",
    "enqueue_run_completion_notification",
    "get_or_create_notification_preference",
    "read_unsubscribe_token",
    "run_buyer_notification_iteration",
    "suppress_buyer_email_for_delivery_event",
    "unsubscribe_buyer",
    "unsubscribe_url",
]
