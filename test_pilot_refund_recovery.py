"""Regression coverage for reviewed refunds and worker/webhook handoff."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import event, select, update
from fastapi import HTTPException
from starlette.requests import Request

from packages.db.models import (AuthenticatedWebhookReceipt, AutopilotActivationPayment,
    BuyerNotificationDelivery, PilotRefund)
from services.billing.autopilot_activation import apply_stripe_autopilot_activation_webhook_event
from services.pilot.refunds import process_refund
from test_pilot_checkout_expiry_matrix import _reviewed_payment, _reviewed_refund_event
from test_pilot_lifecycle import scenario
from test_pilot_review_followups import _mock_real_checkout


def test_locked_reviewed_refund_remains_recoverable(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        existing = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record", reason="payment_review_refund",
            status="processing", amount_cents=9900, idempotency_key=f"pilot-refund:{payment.id}")
        db.add(existing)
        await db.commit()
        execute = db.execute

        async def skip_locked(statement, *args, **kwargs):
            if getattr(getattr(statement, "_for_update_arg", None), "skip_locked", False):
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            return await execute(statement, *args, **kwargs)

        monkeypatch.setattr(db, "execute", skip_locked)
        event = _reviewed_refund_event("evt_review_locked")
        first = await apply_stripe_autopilot_activation_webhook_event(db, event)
        await db.commit()
        # The event must remain eligible for replay while the row is locked.
        assert first["processed"] is False
        assert payment.status == "paid"
        assert payment.metadata_json["pilot_contract_payment_review_required"]
        monkeypatch.setattr(db, "execute", execute)
        replay = await apply_stripe_autopilot_activation_webhook_event(db, event)
        await apply_stripe_autopilot_activation_webhook_event(db,
            _reviewed_refund_event("evt_review_locked_other"))
        assert replay["reason"] == "reviewed_refund_confirmed"
        assert existing.status == "succeeded"
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1

    asyncio.run(scenario(check))


def test_http_webhook_retries_deferred_refund_without_claiming_delivery(monkeypatch):
    from services.api.main import stripe_autopilot_activation_webhook

    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", "whsec_review_recovery")
    monkeypatch.setattr("services.api.main.verify_stripe_webhook_signature", lambda *_: True)

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        existing = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record", reason="payment_review_refund",
            status="processing", amount_cents=9900, idempotency_key=f"pilot-refund:{payment.id}")
        db.add(existing)
        await db.commit()
        # SQLite's default savepoint behavior can persist the claim outside
        # the outer transaction; explicitly BEGIN so rollback models Postgres.
        event.listen(db.bind.sync_engine, "begin", lambda connection: connection.exec_driver_sql("BEGIN"))
        payload = json.dumps(_reviewed_refund_event("evt_http_review_locked")).encode()

        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}

        http_request = Request({"type": "http", "method": "POST",
            "path": "/api/webhooks/stripe/autopilot-activation", "headers": [(b"stripe-signature", b"t=1,v1=test")],
            "scheme": "http", "server": ("test", 80)}, receive)
        execute = db.execute

        async def skip_locked(statement, *args, **kwargs):
            if getattr(getattr(statement, "_for_update_arg", None), "skip_locked", False):
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            return await execute(statement, *args, **kwargs)

        monkeypatch.setattr(db, "execute", skip_locked)
        with pytest.raises(HTTPException) as raised:
            await stripe_autopilot_activation_webhook(http_request, db)
        assert raised.value.status_code == 503
        monkeypatch.setattr(db, "execute", execute)
        assert not (await db.execute(select(AuthenticatedWebhookReceipt))).scalars().all()
        assert (await stripe_autopilot_activation_webhook(http_request, db)).processed is True
        assert (await stripe_autopilot_activation_webhook(http_request, db)).reason == "duplicate_replay"
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1

    asyncio.run(scenario(check))


def test_worker_already_refunded_queues_notice(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        refund = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record", reason="payment_review_refund",
            status="processing", amount_cents=9900, idempotency_key=f"pilot-refund:{payment.id}")
        db.add(refund)
        payment.status = "refunded"
        await db.commit()
        client = SimpleNamespace(create=lambda **_: pytest.fail("unexpected refund POST"),
            retrieve=lambda _: pytest.fail("unexpected refund GET"))
        assert await process_refund(db, refund.id, client=client) == "succeeded"
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1

    asyncio.run(scenario(check))


def test_worker_refreshes_stale_payment_before_refund_post(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        refund = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record", reason="payment_review_refund",
            status="pending", amount_cents=9900, idempotency_key=f"pilot-refund:{payment.id}")
        db.add(refund)
        await db.commit()
        assert (await db.get(AutopilotActivationPayment, payment.id)) is payment
        assert payment.status == "paid"
        async with factory() as webhook_db:
            await webhook_db.execute(update(AutopilotActivationPayment)
                .where(AutopilotActivationPayment.id == payment.id).values(status="refunded"))
            await webhook_db.commit()
        assert payment.status == "paid"  # The worker still holds the old identity-map value.

        class Client:
            async def create(self, **_kwargs):
                pytest.fail("worker posted a second refund for a refunded payment")

            async def retrieve(self, _reference):
                pytest.fail("worker retrieved a refund for a refunded payment")

        assert await process_refund(db, refund.id, client=Client()) == "succeeded"
        assert payment.status == "refunded"
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1

    asyncio.run(scenario(check))


@pytest.mark.parametrize("provider_outcome", ["pending", "error"])
def test_worker_cannot_downgrade_webhook_confirmed_refund(monkeypatch, provider_outcome):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        refund = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record", reason="payment_review_refund",
            status="pending", amount_cents=9900, idempotency_key=f"pilot-refund:{payment.id}")
        db.add(refund)
        await db.commit()

        class Client:
            async def create(self, **_kwargs):
                async with factory() as webhook_db:
                    result = await apply_stripe_autopilot_activation_webhook_event(webhook_db,
                        _reviewed_refund_event("evt_review_worker_race"))
                    assert result["reason"] == "reviewed_refund_confirmed"
                    await webhook_db.commit()
                if provider_outcome == "error":
                    raise TimeoutError("provider response lost")
                return {"object": "refund", "payment_intent": "pi_test_review_record",
                    "amount": 9900, "currency": "usd", "id": "re_test_review_record", "status": "pending"}

        assert await process_refund(db, refund.id, client=Client()) == "succeeded"
        await db.refresh(refund)
        assert refund.status == "succeeded" and refund.provider_refund_id == "re_test_review_record"
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1

    asyncio.run(scenario(check))
