"""Signed reviewed-refund deliveries with rows that cannot be recorded."""
import asyncio
import json
import logging
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.requests import Request

from packages.db.models import (AuditEvent, AuthenticatedWebhookReceipt,
    BuyerNotificationDelivery, PilotRefund)
from services.api.main import stripe_autopilot_activation_webhook
from services.pilot.refunds import record_reviewed_refund
from test_pilot_checkout_expiry_matrix import _reviewed_payment, _reviewed_refund_event
from test_pilot_lifecycle import scenario
from test_pilot_review_followups import _mock_real_checkout


def _request(event):
    payload = json.dumps(event).encode()

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    return Request({"type": "http", "method": "POST",
        "path": "/api/webhooks/stripe/autopilot-activation",
        "headers": [(b"stripe-signature", b"t=1,v1=test")],
        "scheme": "http", "server": ("test", 80)}, receive)


@pytest.mark.parametrize("case, expected_reason", [
    ("no_engagement", "engagement_missing"),
    ("scope_mismatch", "engagement_scope_mismatch"),
    ("refund_scope_mismatch", "refund_scope_mismatch"),
    ("amount_mismatch", "refund_amount_mismatch"),
    ("intent_mismatch", "provider_reference_conflict"),
    ("intent_conflict", "provider_reference_conflict"),
    ("refund_reference_conflict", "provider_reference_conflict"),
    ("integrity_error", "refund_integrity_error"),
])
def test_permanent_reviewed_refund_failure_is_acknowledged_and_audited(
        monkeypatch, caplog, case, expected_reason):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", "whsec_review_outcomes")
    monkeypatch.setattr("services.api.main.verify_stripe_webhook_signature", lambda *_: True)

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        if case == "no_engagement":
            await db.delete(row)
        elif case == "scope_mismatch":
            row.buyer_id = buyer.id + 1
            row.active_slot = 777
        elif case in {"refund_scope_mismatch", "amount_mismatch", "intent_mismatch",
                "intent_conflict", "refund_reference_conflict"}:
            conflicting = case in {"intent_conflict", "refund_reference_conflict"}
            db.add(PilotRefund(engagement_id=row.id + 100 if case == "refund_scope_mismatch" else row.id,
                payment_id=payment.id,
                provider_payment_intent_id="pi_test_review_record" if case in {
                    "intent_conflict", "refund_scope_mismatch", "amount_mismatch"} else "pi_other",
                provider_refund_id="re_test_review_record" if case == "refund_reference_conflict" else None,
                reason="confirmed_duplicate_charge" if conflicting else "payment_review_refund",
                status="pending", amount_cents=4900 if case == "amount_mismatch" else 9900,
                idempotency_key=f"pilot-other:{case}"))
        else:
            async def fail_notification(*_args, **_kwargs):
                raise IntegrityError("forced notification insert", {}, Exception("forced"))
            monkeypatch.setattr("services.messaging.buyer_notifications.enqueue_refund_notification",
                fail_notification)
        await db.commit()

        event = _reviewed_refund_event(f"evt_outcome_{case}")
        with caplog.at_level(logging.WARNING, logger="services.billing.autopilot_activation"):
            response = await stripe_autopilot_activation_webhook(_request(event), db)
        assert response.processed is True
        assert response.reason == "reviewed_refund_confirmed"
        assert payment.status == "refunded"
        assert payment.refund_credit_eligibility_status == "refunded"
        assert not (payment.metadata_json or {}).get("pilot_contract_payment_review_required")
        audits = (await db.execute(select(AuditEvent).where(
            AuditEvent.event_type == "autopilot.activation_payment_reviewed_refund_confirmed"))).scalars().all()
        assert len(audits) == 1
        assert audits[0].payload_json["pilot_refund_recorded"] is False
        assert audits[0].payload_json["pilot_refund_id"] is None
        assert audits[0].payload_json["pilot_refund_recording_reason"] == expected_reason
        assert any(expected_reason in record.message for record in caplog.records
            if record.name == "services.billing.autopilot_activation" and record.levelno == logging.WARNING)
        assert len((await db.execute(select(AuthenticatedWebhookReceipt))).scalars().all()) == 1
        assert not (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()
        assert (await stripe_autopilot_activation_webhook(_request(event), db)).reason == "duplicate_replay"
        if case == "no_engagement":
            assert not (await db.execute(select(PilotRefund))).scalars().all()
        if case == "scope_mismatch":
            assert row.active_slot == 777

    asyncio.run(scenario(check))


def test_invalid_reviewed_refund_intent_is_permanent(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        result = await record_reviewed_refund(db, payment, row,
            provider_payment_intent_id="invalid")
        assert result.refund is None
        assert result.reason == "invalid_payment_intent"
        assert not (await db.execute(select(PilotRefund))).scalars().all()

    asyncio.run(scenario(check))
