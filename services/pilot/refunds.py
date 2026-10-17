from __future__ import annotations

from dataclasses import dataclass
import os
import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from packages.db.models import AutopilotActivationPayment, PilotRefund
from services.billing.autopilot_activation import autopilot_stripe_config, update_autopilot_activation_payment_status


@dataclass(frozen=True)
class ReviewedRefundRecording:
    refund: PilotRefund | None = None
    reason: str | None = None


async def record_reviewed_refund(db, payment, engagement, *,
                                 provider_payment_intent_id: str,
                                 provider_refund_id: str | None = None) -> ReviewedRefundRecording:
    """Record a validated provider refund while payment/engagement locks are held."""
    if engagement is None:
        return ReviewedRefundRecording(reason="engagement_missing")
    if (engagement.buyer_id, engagement.vehicle_request_id,
            engagement.activation_request_id) != (payment.buyer_id,
            payment.vehicle_request_id, payment.activation_request_id):
        return ReviewedRefundRecording(reason="engagement_scope_mismatch")
    if not provider_payment_intent_id.startswith("pi_"):
        return ReviewedRefundRecording(reason="invalid_payment_intent")
    reference = provider_refund_id if str(provider_refund_id or "").startswith("re_") else None
    scope = (PilotRefund.payment_id == payment.id,
        PilotRefund.reason != "confirmed_duplicate_charge")
    refund = (await db.execute(select(PilotRefund).where(*scope)
        .with_for_update(skip_locked=True))).scalar_one_or_none()
    if refund is None:
        # A plain MVCC read distinguishes an absent row from one SKIP LOCKED
        # omitted. Never wait for the worker's row while holding the payment.
        existing_id = (await db.execute(select(PilotRefund.id).where(*scope)
            .limit(1))).scalar_one_or_none()
        if existing_id is not None:
            return ReviewedRefundRecording(reason="refund_row_locked")
    intent_refund = (await db.execute(select(PilotRefund).where(
        PilotRefund.provider_payment_intent_id == provider_payment_intent_id))).scalar_one_or_none()
    reference_refund = (await db.execute(select(PilotRefund).where(
        PilotRefund.provider_refund_id == reference))).scalar_one_or_none() if reference else None
    if any(other is not None and (refund is None or other.id != refund.id)
           for other in (intent_refund, reference_refund)):
        return ReviewedRefundRecording(reason="provider_reference_conflict")
    if refund is not None and refund.engagement_id != engagement.id:
        return ReviewedRefundRecording(reason="refund_scope_mismatch")
    if refund is not None and refund.amount_cents != payment.amount_cents:
        return ReviewedRefundRecording(reason="refund_amount_mismatch")
    if refund is not None and refund.provider_payment_intent_id not in {None, provider_payment_intent_id}:
        return ReviewedRefundRecording(reason="provider_reference_conflict")
    try:
        async with db.begin_nested():
            if refund is None:
                refund = PilotRefund(engagement_id=engagement.id, payment_id=payment.id,
                    provider_payment_intent_id=provider_payment_intent_id, provider_refund_id=reference,
                    reason="payment_review_refund", status="succeeded", amount_cents=payment.amount_cents,
                    idempotency_key=f"pilot-refund:{payment.id}")
                db.add(refund)
            refund.status, refund.failure_code = "succeeded", None
            refund.provider_payment_intent_id = provider_payment_intent_id
            if reference and not refund.provider_refund_id:
                refund.provider_refund_id = reference
            await db.flush()
            from services.messaging.buyer_notifications import enqueue_refund_notification
            await enqueue_refund_notification(db, refund=refund, buyer_id=payment.buyer_id)
    except IntegrityError:
        # A conflicting provider reference must not abort the signed webhook
        # or attach another payment's refund to this buyer.
        return ReviewedRefundRecording(reason="refund_integrity_error")
    return ReviewedRefundRecording(refund=refund)


class StripeRefundClient:
    def __init__(self, config):
        self.config = config

    async def create(self, *, payment_intent: str, amount_cents: int, idempotency_key: str, reason: str) -> dict:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.post("https://api.stripe.com/v1/refunds", headers={
                "Authorization": f"Bearer {self.config.secret_key}", "Stripe-Version": self.config.api_version,
                "Idempotency-Key": idempotency_key,
            }, data={"payment_intent": payment_intent, "amount": str(amount_cents),
                     "reason": "duplicate" if reason == "confirmed_duplicate_charge" else "requested_by_customer"})
            response.raise_for_status()
            return response.json()

    async def retrieve(self, refund_id: str) -> dict:
        if not refund_id.startswith("re_") or not refund_id.replace("_", "").isalnum():
            raise ValueError("invalid_refund_reference")
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.get(f"https://api.stripe.com/v1/refunds/{refund_id}", headers={
                "Authorization": f"Bearer {self.config.secret_key}", "Stripe-Version": self.config.api_version})
            response.raise_for_status()
            return response.json()


async def process_refund(db, refund_id: int, *, client=None) -> str:
    config = autopilot_stripe_config()
    if client is None:
        if os.getenv("OTDZEN_PILOT_REFUNDS_ENABLED", "false").lower() != "true" or config.mode not in {"test", "live"} or not config.secret_key:
            return "disabled"
        client = StripeRefundClient(config)
    async with db.begin():
        refund = (await db.execute(select(PilotRefund).where(PilotRefund.id == refund_id)
            .with_for_update().execution_options(populate_existing=True))).scalar_one()
        if refund.status not in {"pending", "processing"}:
            return refund.status
        payment = (await db.execute(select(AutopilotActivationPayment)
            .where(AutopilotActivationPayment.id == refund.payment_id)
            # Wait for any concurrent confirmation before claiming a Stripe call.
            # Reviewed webhooks use SKIP LOCKED on the refund row to avoid a cycle.
            .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
        if not payment or payment.mode != config.mode or not refund.provider_payment_intent_id or payment.amount_cents != refund.amount_cents:
            refund.status, refund.failure_code = "review_required", "payment_refund_scope_mismatch"
            return refund.status
        duplicate = refund.reason == "confirmed_duplicate_charge"
        if payment.status == "refunded" and not duplicate:
            refund.status = "succeeded"
            refund.failure_code = None
            from services.messaging.buyer_notifications import enqueue_refund_notification
            await enqueue_refund_notification(db, refund=refund, buyer_id=payment.buyer_id)
            return refund.status
        if payment.status not in ({"paid", "refunded"} if duplicate else {"paid"}):
            refund.status, refund.failure_code = "review_required", "payment_not_paid"
            return refund.status
        if refund.status == "pending" and refund.attempts >= 3:
            refund.status, refund.failure_code = "review_required", "refund_attempt_limit"
            return refund.status
        payment_intent, amount, key, reason = refund.provider_payment_intent_id, refund.amount_cents, refund.idempotency_key, refund.reason
        reference = refund.provider_refund_id
        refund.status = "reconciling" if reference else "sending"
        refund.attempts += int(not reference)
    # A crash here leaves durable sending state. It is never blindly POSTed again.
    try:
        result = await client.retrieve(reference) if reference else await client.create(
            payment_intent=payment_intent, amount_cents=amount, idempotency_key=key, reason=reason)
        if (result.get("object") != "refund" or result.get("payment_intent") != payment_intent
                or result.get("amount") != amount or result.get("currency") != "usd"
                or not str(result.get("id", "")).startswith("re_")):
            raise ValueError("refund_receipt_mismatch")
    except Exception:
        async with db.begin():
            refund = (await db.execute(select(PilotRefund).where(PilotRefund.id == refund_id)
                .with_for_update().execution_options(populate_existing=True))).scalar_one()
            if refund.status == "succeeded":
                return refund.status
            refund.status, refund.failure_code = "review_required", "refund_outcome_requires_reconciliation"
        return "review_required"
    async with db.begin():
        refund = (await db.execute(select(PilotRefund).where(PilotRefund.id == refund_id)
            .with_for_update().execution_options(populate_existing=True))).scalar_one()
        if refund.status == "succeeded":
            return refund.status
        refund.provider_refund_id = result["id"]
        refund.status = {"succeeded": "succeeded", "pending": "processing"}.get(result.get("status"), "review_required")
        if refund.status == "succeeded" and not duplicate:
            payment = await db.get(AutopilotActivationPayment, refund.payment_id)
            update_autopilot_activation_payment_status(payment, status="refunded", reason="pilot_automatic_refund_confirmed",
                                                       provider_summary={"refund_id": result["id"], "amount": amount, "status": "succeeded"})
            payment.refund_credit_eligibility_status = "refunded"
            from services.messaging.buyer_notifications import enqueue_refund_notification
            await enqueue_refund_notification(db, refund=refund, buyer_id=payment.buyer_id)
    return refund.status


async def queue_confirmed_duplicate(db, payment, *, event, obj, config) -> bool:
    """Called only behind the existing authenticated Stripe webhook boundary.

    Match the entire purchased scope and a second successful, fully received
    PaymentIntent. Refunding it must not revoke the original paid entitlement.
    """
    from types import SimpleNamespace
    from packages.db.models import PilotEngagement
    from services.billing.autopilot_activation import _validate_stripe_event_scope
    event_type = event.get("type")
    is_intent = event_type == "payment_intent.succeeded" and obj.get("status") == "succeeded"
    is_session = event_type == "checkout.session.completed" and obj.get("payment_status") == "paid"
    candidate = str((obj.get("id") if is_intent else obj.get("payment_intent")) or "")
    if (not (is_intent or is_session)
            or payment.status not in {"paid", "refunded"} or not payment.payment_intent_id
            or candidate == payment.payment_intent_id or not candidate.startswith("pi_")
            or (is_intent and (type(obj.get("amount_received")) is not int
                or obj["amount_received"] != payment.amount_cents))):
        return False
    shadow = SimpleNamespace(**{key: getattr(payment, key) for key in (
        "id", "activation_request_id", "vehicle_request_id", "buyer_id", "beta_policy_version",
        "mode", "currency", "amount_cents")},
        checkout_session_id=str(obj.get("id")) if is_session else payment.checkout_session_id,
        payment_intent_id=candidate)
    if _validate_stripe_event_scope(shadow, event=event, event_type=event_type, obj=obj, config=config):
        return False
    row = (await db.execute(select(PilotEngagement).where(PilotEngagement.activation_request_id == payment.activation_request_id))).scalar_one_or_none()
    if not row or row.buyer_id != payment.buyer_id or row.vehicle_request_id != payment.vehicle_request_id:
        return False
    existing = (await db.execute(select(PilotRefund).where(PilotRefund.provider_payment_intent_id == candidate))).scalar_one_or_none()
    if existing:
        return existing.payment_id == payment.id
    db.add(PilotRefund(engagement_id=row.id, payment_id=payment.id, provider_payment_intent_id=candidate,
        reason="confirmed_duplicate_charge", amount_cents=payment.amount_cents, idempotency_key=f"pilot-duplicate:{payment.id}:{candidate}"))
    await db.flush()
    return True
