"""Contract refund delivery and payment hold regressions; no provider network calls."""
import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select

from packages.core.time import utc_now
from packages.schemas.core import AutopilotActivationPaymentGateOut
from packages.db.models import (AutopilotActivationPayment, AutopilotOutreachRun, BuyerNotificationDelivery,
    PilotRefund, PilotReport)
from services.billing.autopilot_activation import (apply_stripe_autopilot_activation_webhook_event,
    payment_gate_summary)
from services.messaging.buyer_notifications import (NOTIFICATION_REPORT_READY,
    NOTIFICATION_RUN_COMPLETION, NOTIFICATION_REFUND, _render_delivery,
    enqueue_refund_notification, enqueue_run_completion_notification,
    run_buyer_notification_iteration)
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import accept_contract, queue_refund, synchronize_payment
from services.pilot.reports import complete_report
from services.pilot.worker import run_pilot_delivery_iteration
from test_buyer_notifications import CapturingAdapter, _configure_email
from test_pilot_lifecycle import engagement, scenario
from test_pilot_review_followups import _stripe_event


@pytest.mark.parametrize("refund_state", ["queued", "refunded"])
def test_zero_quote_report_and_completion_notices_survive_contract_refund(monkeypatch, refund_state):
    _configure_email(monkeypatch)

    async def check(db, buyer, request, _factory):
        row, payment = await engagement(db, buyer, request)
        row.delivery_due_at = utc_now() - timedelta(seconds=1)
        report = await complete_report(db, row)
        assert report.snapshot["usable_quote_count"] == 0
        refund = (await db.execute(select(PilotRefund))).scalar_one()
        assert refund.reason == "zero_usable_quotes"
        assert payment.refund_credit_eligibility_status == "refund_queued"
        completion = BuyerNotificationDelivery(buyer_id=buyer.id,
            notification_type=NOTIFICATION_RUN_COMPLETION, source_entity_type="pilot_report",
            source_entity_id=str(report.id), status="pending")
        db.add(completion)
        if refund_state == "refunded":
            payment.status = "refunded"
            payment.refunded_at = utc_now()
            payment.refund_credit_eligibility_status = "refunded"
            refund.status = "succeeded"
            await enqueue_refund_notification(db, refund=refund, buyer_id=buyer.id)
            run = AutopilotOutreachRun(buyer_id=buyer.id, vehicle_request_id=request.id,
                activation_request_id=row.activation_request_id, preflight_report_id=1,
                status="sent", idempotency_key="round4-completed-run",
                side_effect_counts_json={"dispatches_sent": 1})
            db.add(run)
            await db.flush()
            await enqueue_run_completion_notification(db, outreach_run=run)
        await db.commit()
        adapter = CapturingAdapter()
        result = await run_buyer_notification_iteration(db, adapter=adapter)
        expected = 4 if refund_state == "refunded" else 2
        assert result.sent == expected and result.skipped == 0
        assert len(adapter.calls) == expected
        deliveries = (await db.execute(select(BuyerNotificationDelivery))).scalars().all()
        assert {d.notification_type for d in deliveries if d.status == "sent"} == {
            NOTIFICATION_REPORT_READY, NOTIFICATION_RUN_COMPLETION,
            *([NOTIFICATION_REFUND] if refund_state == "refunded" else [])}

    asyncio.run(scenario(check))


@pytest.mark.parametrize("hold", ["contract_review", "expiry_review", "unrelated_refund"])
def test_report_notice_rejects_review_holds_and_unrelated_refunds(monkeypatch, hold):
    _configure_email(monkeypatch)

    async def check(db, buyer, request, _factory):
        row, payment = await engagement(db, buyer, request)
        row.delivery_due_at = utc_now() - timedelta(seconds=1)
        report = await complete_report(db, row)
        db.add(BuyerNotificationDelivery(buyer_id=buyer.id,
            notification_type=NOTIFICATION_RUN_COMPLETION, source_entity_type="pilot_report",
            source_entity_id=str(report.id), status="pending"))
        run = AutopilotOutreachRun(buyer_id=buyer.id, vehicle_request_id=request.id,
            activation_request_id=row.activation_request_id, preflight_report_id=1,
            status="sent", idempotency_key=f"round4-blocked-{hold}",
            side_effect_counts_json={"dispatches_sent": 1})
        db.add(run)
        await db.flush()
        await enqueue_run_completion_notification(db, outreach_run=run)
        if hold == "contract_review":
            payment.metadata_json = {"pilot_contract_payment_review_required": "stale_contract"}
        elif hold == "expiry_review":
            payment.metadata_json = {"checkout_expiration_requires_review": True}
        else:
            refund = (await db.execute(select(PilotRefund))).scalar_one()
            refund.reason = "confirmed_duplicate_charge"
        await db.commit()
        deliveries = (await db.execute(select(BuyerNotificationDelivery))).scalars().all()
        for delivery in deliveries:
            with pytest.raises(ValueError, match="pilot payment"):
                await _render_delivery(db, delivery=delivery, buyer=buyer,
                    preference_url="https://otdzen.example/preferences")

    asyncio.run(scenario(check))


def test_hold_codes_and_refund_queued_completion():
    async def check(db, buyer, request, _factory):
        row, payment = await engagement(db, buyer, request)
        row.delivery_due_at = utc_now() - timedelta(seconds=1)
        payment.refund_credit_eligibility_status = "refund_queued"
        await synchronize_payment(db, row)
        assert row.exception_code == "pilot_refund_queued"
        gate = payment_gate_summary(payment)
        assert gate["payment_hold_reason"] == "pilot_refund_queued"
        assert gate["label"] == "Refund in progress"
        assert AutopilotActivationPaymentGateOut.model_validate(gate).payment_hold_reason == "pilot_refund_queued"
        payment.refund_credit_eligibility_status = "not_evaluated"
        payment.metadata_json = {"checkout_expiration_requires_review": True}
        await synchronize_payment(db, row)
        assert row.exception_code == "checkout_expiration_requires_review"
        gate = payment_gate_summary(payment)
        assert gate["payment_hold_reason"] == "checkout_expiration_requires_review"
        assert gate["label"] == "Checkout review required"
        assert AutopilotActivationPaymentGateOut.model_validate(gate).payment_hold_reason == "checkout_expiration_requires_review"
        payment.metadata_json = {}
        await synchronize_payment(db, row)
        assert row.exception_code is None and row.status == "collecting"
        payment.status = "refunded"
        assert payment_gate_summary(payment)["label"] == "Refunded"
    asyncio.run(scenario(check))


def test_refund_queued_does_not_skip_due_report(monkeypatch):
    monkeypatch.setenv("OTDZEN_PILOT_REFUNDS_ENABLED", "false")

    async def check(db, buyer, request, _factory):
        row, _payment = await engagement(db, buyer, request)
        row.delivery_due_at = utc_now() - timedelta(seconds=1)
        await queue_refund(db, row, "zero_usable_quotes")
        await db.commit()
        result = await run_pilot_delivery_iteration(db)
        assert result["reports_completed"] == 1
        assert (await db.execute(select(PilotReport))).scalar_one().engagement_id == row.id
        assert row.exception_code is None

    asyncio.run(scenario(check))


def test_contract_refund_confirmation_email_delivers(monkeypatch):
    _configure_email(monkeypatch)

    async def check(db, buyer, request, _factory):
        row, payment = await engagement(db, buyer, request)
        refund = await queue_refund(db, row, "zero_usable_quotes")
        refund.status = "succeeded"
        payment.status = "refunded"
        payment.refunded_at = utc_now()
        await enqueue_refund_notification(db, refund=refund, buyer_id=buyer.id)
        await db.commit()
        adapter = CapturingAdapter()
        result = await run_buyer_notification_iteration(db, adapter=adapter)
        assert result.sent == 1 and result.skipped == 0
        assert len(adapter.calls) == 1

    asyncio.run(scenario(check))


def test_paid_payment_binds_charge_for_charge_only_refund(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        payment = AutopilotActivationPayment(activation_request_id=row.activation_request_id,
            buyer_id=buyer.id, vehicle_request_id=request.id, idempotency_key="charge-binding",
            provider="stripe", status="checkout_created", mode="mock", amount_cents=9900,
            currency="usd", payment_intent_id="pi_charge_binding")
        db.add(payment)
        await db.flush()
        paid = _stripe_event(payment, "evt_charge_paid", "payment_intent.succeeded",
            "pi_charge_binding")
        paid["data"]["object"]["latest_charge"] = "ch_charge_binding"
        assert (await apply_stripe_autopilot_activation_webhook_event(db, paid))["processed"]
        assert payment.refund_credit_basis_json["provider_charge_id"] == "ch_charge_binding"
        refunded = {"id": "evt_charge_refunded", "type": "refund.succeeded", "livemode": False,
            "data": {"object": {"object": "refund", "id": "re_charge_binding",
                "charge": "ch_charge_binding", "amount": 9900, "currency": "usd",
                "status": "succeeded"}}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, refunded)
        assert result["processed"] is True and payment.status == "refunded"
    asyncio.run(scenario(check))


@pytest.mark.parametrize("hold,code", [
    ("expiry", "checkout_expiration_requires_review"),
    ("refund", "pilot_refund_queued"),
])
def test_dispatch_executor_reports_distinct_payment_hold(hold, code):
    import test_autopilot_dispatch_executor as fixture

    async def check():
        engine, factory = await fixture._session_factory()
        try:
            async with factory() as db:
                ids = await fixture._seed_approved_run(db)
                payment = await db.get(AutopilotActivationPayment, ids["payment_id"])
                if hold == "expiry":
                    payment.metadata_json = {"checkout_expiration_requires_review": True}
                else:
                    payment.refund_credit_eligibility_status = "refund_queued"
                await db.commit()
                transport = fixture.StubEmailTransport()
                with pytest.raises(fixture.AutopilotDispatchBlocked, match=code):
                    await fixture.execute_autopilot_stub_dispatch(db,
                        outreach_run_id=ids["run_id"], target_envelope_id=ids["envelope_id"],
                        transport=transport, kill_switch_enabled=lambda: False)
                assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(check())
