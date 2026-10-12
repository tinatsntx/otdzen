"""PR #83 payment, contract and dispatch regressions (provider calls are mocked)."""
import asyncio
import json
from datetime import timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from packages.core.time import utc_now
from packages.db.models import (ApprovalGate, AutopilotActivationPayment, AutopilotActivationRequest,
    AutopilotOutreachRun, AuditEvent, PilotRefund, Purchase)
from packages.core.enums import GateStatus, GateType
from services.messaging.buyer_notifications import (enqueue_payment_receipt_notification,
    enqueue_pending_approval_notification, enqueue_run_completion_notification, _render_delivery)
from services.billing.autopilot_activation import (
    apply_stripe_autopilot_activation_webhook_event,
    create_autopilot_activation_checkout, payment_event_payload, payment_gate_summary_for_db,
)
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import PilotBlocked, accept_contract, cancel, synchronize_payment
from services.pilot.benefits import grant_is_paid
from services.pilot.worker import run_pilot_delivery_iteration
from test_pilot_lifecycle import scenario


def _stripe_event(payment, event_id, event_type, object_id, *, payment_intent=None):
    scope = {"activation_payment_id": str(payment.id),
        "activation_request_id": str(payment.activation_request_id),
        "vehicle_request_id": str(payment.vehicle_request_id),
        "buyer_id": str(payment.buyer_id),
        "beta_policy_version": payment.beta_policy_version}
    if event_type.startswith("checkout.session"):
        obj = {"object": "checkout.session", "id": object_id, "mode": "payment",
            "payment_status": "paid" if event_type.endswith("completed") else "unpaid",
            "amount_total": payment.amount_cents, "currency": payment.currency,
            "payment_intent": payment_intent, "metadata": scope}
    else:
        obj = {"object": "payment_intent", "id": object_id, "status": "succeeded",
            "amount": payment.amount_cents, "amount_received": payment.amount_cents,
            "currency": payment.currency, "metadata": scope}
    return {"id": event_id, "type": event_type, "livemode": False, "data": {"object": obj}}


def _mock_real_checkout(monkeypatch, sessions):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_SECRET_KEY", "sk_test_mocked")
    monkeypatch.setenv("OTDZEN_STRIPE_AUTOPILOT_PRICE_ID", "price_mocked")
    async def ready(_db):
        return []
    monkeypatch.setattr("services.pilot.lifecycle.launch_blockers", ready)
    payloads = iter({"object": "checkout.session", "id": session_id,
        "url": f"https://checkout.stripe.com/{session_id}", "mode": "payment",
        "livemode": False, "status": "open", "payment_status": "unpaid",
        "amount_total": 9900, "currency": "usd", "payment_intent": intent_id}
        for session_id, intent_id in sessions)
    monkeypatch.setattr("services.billing.autopilot_activation._create_stripe_checkout_session",
        lambda **_kwargs: next(payloads))
    monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
        lambda *_args: "expired")


def test_reaccept_current_contract_expires_open_checkout_before_mutation(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_terms_old", "pi_test_terms_old"),
        ("cs_test_terms_new", None)])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        first = await create_autopilot_activation_checkout(db, activation=activation)
        payment = first["payment"]
        assert row.active_slot == 1
        bumped = {**contract(), "version": "new-terms"}
        monkeypatch.setattr("services.pilot.lifecycle.contract", lambda: bumped)
        assert (await payment_gate_summary_for_db(db, payment))["checkout_available"] is False
        fresh = await accept_contract(db, buyer, request, contract_sha256=digest(bumped), purchase_within_days=30)
        assert fresh.contract_version == "new-terms"
        assert payment.status == "expired"
        assert payment.checkout_session_id is None and payment.payment_intent_id is None
        assert row.active_slot is None and row.payment_id is None
        assert "cs_test_terms_old" in payment.metadata_json["invalidated_checkout_session_ids"]
        second = await create_autopilot_activation_checkout(db, activation=activation)
        assert second["checkout_available"] is True
        assert payment.checkout_session_id == "cs_test_terms_new" and payment.payment_intent_id is None
    asyncio.run(scenario(check))


def test_expired_webhook_cannot_rebind_replaced_checkout_or_intent(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_stale", "pi_test_stale"),
        ("cs_test_current", None)])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        request.radius_miles = 999
        await create_autopilot_activation_checkout(db, activation=activation)
        assert payment.status == "expired" and payment.checkout_session_id is None
        expired = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_expired_old", "checkout.session.expired",
                "cs_test_stale", payment_intent="pi_test_stale"))
        assert expired["processed"] is True
        assert payment.checkout_session_id is None and payment.payment_intent_id is None
        request.radius_miles = 100
        replacement = await create_autopilot_activation_checkout(db, activation=activation)
        assert replacement["checkout_available"] is True
        assert payment.checkout_session_id == "cs_test_current" and payment.payment_intent_id is None
        paid = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_paid_current", "checkout.session.completed",
                "cs_test_current", payment_intent="pi_test_current"))
        assert paid["processed"] is True and payment.status == "paid"
        assert payment.payment_intent_id == "pi_test_current"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
    asyncio.run(scenario(check))


@pytest.mark.parametrize("event_kind", ["payment_intent", "checkout_session"])
def test_late_invalidated_charge_queues_duplicate_without_tainting_valid_payment(monkeypatch, event_kind):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        old_session, old_intent = payment.checkout_session_id, payment.payment_intent_id
        request.radius_miles = 999
        await create_autopilot_activation_checkout(db, activation=activation)
        request.radius_miles = 100
        await create_autopilot_activation_checkout(db, activation=activation)
        current_intent = payment.payment_intent_id
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_current_paid", "payment_intent.succeeded", current_intent))
        assert result["processed"] is True and payment.status == "paid"
        late = (_stripe_event(payment, "evt_old_paid", "payment_intent.succeeded", old_intent)
            if event_kind == "payment_intent" else _stripe_event(payment, "evt_old_paid",
                "checkout.session.completed", old_session, payment_intent=old_intent))
        result = await apply_stripe_autopilot_activation_webhook_event(db, late)
        refunds = (await db.execute(select(PilotRefund).where(
            PilotRefund.provider_payment_intent_id == old_intent))).scalars().all()
        assert result["reason"] == "duplicate_charge_refund_queued"
        assert len(refunds) == 1 and refunds[0].reason == "confirmed_duplicate_charge"
        assert payment.payment_intent_id == current_intent
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert (await payment_gate_summary_for_db(db, payment))["eligible_for_live_outreach"] is True
    asyncio.run(scenario(check))


def test_closed_engagement_late_success_keeps_payment_valid(monkeypatch):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        session_id, intent_id = payment.checkout_session_id, payment.payment_intent_id
        paid = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_closed_first", "payment_intent.succeeded", intent_id))
        assert paid["processed"] is True and payment.status == "paid"
        row.completed_at = utc_now()
        row.status = "completed"
        repeated = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_closed_second", "checkout.session.completed",
                session_id, payment_intent=intent_id))
        assert repeated["processed"] is True
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        gate = await payment_gate_summary_for_db(db, payment)
        assert gate["payment_collected"] is True
        assert gate["eligible_for_live_outreach"] is False
    asyncio.run(scenario(check))


def test_repeated_checkout_reuses_current_open_session(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_once", None)])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        first = await create_autopilot_activation_checkout(db, activation=activation)
        second = await create_autopilot_activation_checkout(db, activation=activation)
        assert second["checkout_available"] is True
        assert second["checkout_url"] == first["checkout_url"]
        assert second["external_provider_called"] is False
        assert second["payment"].checkout_session_id == "cs_test_once"
    asyncio.run(scenario(check))


def test_natural_expired_webhook_releases_slot_and_allows_fresh_checkout(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_natural_old", "pi_test_natural_old"),
        ("cs_test_natural_new", None)])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        assert row.active_slot == 1
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_natural_expired", "checkout.session.expired",
                "cs_test_natural_old", payment_intent="pi_test_natural_old"))
        assert result["processed"] is True
        assert payment.status == "expired" and payment.checkout_session_id is None
        assert payment.payment_intent_id is None and payment.checkout_url is None
        assert row.active_slot is None and row.payment_id is None
        replacement = await create_autopilot_activation_checkout(db, activation=activation)
        assert replacement["checkout_available"] is True
        assert payment.checkout_session_id == "cs_test_natural_new" and payment.payment_intent_id is None
        paid = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_natural_new_paid", "checkout.session.completed",
                "cs_test_natural_new", payment_intent="pi_test_natural_new"))
        assert paid["processed"] is True and payment.status == "paid"
    asyncio.run(scenario(check))


def test_failed_attempt_keeps_open_session_for_retry(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_retry", "pi_test_retry")])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        first_url = payment.checkout_url
        failed = _stripe_event(payment, "evt_retry_failed", "payment_intent.payment_failed", "pi_test_retry")
        failed["data"]["object"]["status"] = "requires_payment_method"
        result = await apply_stripe_autopilot_activation_webhook_event(db, failed)
        assert result["processed"] is True and payment.status == "checkout_created"
        assert row.active_slot == 1
        retry = await create_autopilot_activation_checkout(db, activation=activation)
        assert retry["checkout_url"] == first_url
        assert retry["external_provider_called"] is False
        paid = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_retry_paid", "checkout.session.completed",
                "cs_test_retry", payment_intent="pi_test_retry"))
        assert paid["processed"] is True and payment.status == "paid"
    asyncio.run(scenario(check))


def test_reaccept_does_not_replace_terms_when_checkout_expiry_is_uncertain(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_uncertain", "pi_test_uncertain")])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        old_version = row.contract_version
        bumped = {**contract(), "version": "uncertain-new-terms"}
        monkeypatch.setattr("services.pilot.lifecycle.contract", lambda: bumped)
        monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
            lambda *_args: "open")
        with pytest.raises(PilotBlocked, match="checkout_expiration_requires_review"):
            await accept_contract(db, buyer, request, contract_sha256=digest(bumped), purchase_within_days=30)
        assert row.contract_version == old_version
        assert payment.checkout_session_id == "cs_test_uncertain"
        assert payment.metadata_json["checkout_expiration_requires_review"] is True
        assert (await payment_gate_summary_for_db(db, payment))["checkout_available"] is False
    asyncio.run(scenario(check))


def test_legacy_paid_charge_does_not_become_contract_invalid_on_closure(monkeypatch):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row)
        db.add(payment)
        await db.flush()
        row.completed_at = utc_now()
        row.status = "completed"
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_legacy_closed", "payment_intent.succeeded",
                payment.payment_intent_id))
        assert result["processed"] is True
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert (await payment_gate_summary_for_db(db, payment))["eligible_for_live_outreach"] is False
    asyncio.run(scenario(check))


def test_late_invalidated_charge_after_primary_refund_gets_duplicate_refund(monkeypatch):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        old_intent = payment.payment_intent_id
        request.radius_miles = 999
        await create_autopilot_activation_checkout(db, activation=activation)
        request.radius_miles = 100
        await create_autopilot_activation_checkout(db, activation=activation)
        current_intent = payment.payment_intent_id
        await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_primary_before_refund", "payment_intent.succeeded", current_intent))
        payment.status = "refunded"
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_duplicate_after_refund", "payment_intent.succeeded", old_intent))
        refunds = (await db.execute(select(PilotRefund).where(
            PilotRefund.provider_payment_intent_id == old_intent))).scalars().all()
        assert result["reason"] == "duplicate_charge_refund_queued"
        assert len(refunds) == 1 and payment.status == "refunded"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
    asyncio.run(scenario(check))


def test_cancelling_unpaid_engagement_expires_open_checkout(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_cancel_open", "pi_test_cancel_open")])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        await cancel(db, row)
        assert row.cancelled_at is not None and row.active_slot is None
        assert payment.status == "expired"
        assert payment.checkout_session_id is None and payment.payment_intent_id is None
        assert "cs_test_cancel_open" in payment.metadata_json["invalidated_checkout_session_ids"]
        assert (await db.execute(select(PilotRefund))).scalars().all() == []
    asyncio.run(scenario(check))


def test_failed_checkout_attempt_can_succeed_with_new_intent_out_of_order(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_retry_new_intent", "pi_test_retry_failed")])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        failed = _stripe_event(payment, "evt_retry_new_failed", "payment_intent.payment_failed",
            "pi_test_retry_failed")
        failed["data"]["object"]["status"] = "requires_payment_method"
        await apply_stripe_autopilot_activation_webhook_event(db, failed)
        assert payment.status == "checkout_created" and payment.payment_intent_id is None
        succeeded = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_retry_new_succeeded", "payment_intent.succeeded",
                "pi_test_retry_success"))
        assert succeeded["processed"] is True and payment.status == "paid"
        completed = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_retry_new_completed", "checkout.session.completed",
                "cs_test_retry_new_intent", payment_intent="pi_test_retry_success"))
        assert completed["processed"] is True and payment.payment_intent_id == "pi_test_retry_success"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
    asyncio.run(scenario(check))


def test_expiry_invalidates_failed_attempt_intent(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_failed_expiry", "pi_test_failed_expiry")])
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        failed = _stripe_event(payment, "evt_failed_before_expiry", "payment_intent.payment_failed",
            "pi_test_failed_expiry")
        failed["data"]["object"]["status"] = "requires_payment_method"
        await apply_stripe_autopilot_activation_webhook_event(db, failed)
        await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, "evt_expiry_after_failed", "checkout.session.expired",
                "cs_test_failed_expiry", payment_intent=None))
        assert "pi_test_failed_expiry" in payment.metadata_json["invalidated_payment_intent_ids"]
        assert payment.payment_intent_id is None and payment.checkout_session_id is None
    asyncio.run(scenario(check))


def test_closed_paid_audit_payload_uses_actual_outreach_gate(monkeypatch):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row, metadata={"pilot_engagement_id": row.id,
            "pilot_contract": row.contract_snapshot,
            "pilot_contract_sha256": digest(row.contract_snapshot)})
        db.add(payment)
        await db.flush()
        row.completed_at = utc_now()
        row.status = "completed"
        gate = await payment_gate_summary_for_db(db, payment)
        assert gate["eligible_for_live_outreach"] is False
        event = payment_event_payload(payment,
            eligible_for_live_outreach=gate["eligible_for_live_outreach"])
        assert event["eligible_for_live_outreach"] is False
    asyncio.run(scenario(check))


def _ready_mock(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    async def ready(_db):
        return []
    monkeypatch.setattr("services.pilot.lifecycle.launch_blockers", ready)


def _payment(row, *, status="paid", metadata=None):
    return AutopilotActivationPayment(
        activation_request_id=row.activation_request_id, buyer_id=row.buyer_id,
        vehicle_request_id=row.vehicle_request_id, idempotency_key=f"review-{row.id}",
        provider="stripe", status=status, mode="mock", amount_cents=9900,
        currency="usd", payment_intent_id=f"pi_review_{row.id}",
        paid_at=utc_now() if status == "paid" else None,
        metadata_json=metadata or {},
    )


@pytest.mark.parametrize("hold", ["review", "expiry", "refund_queued", "refunded"])
def test_queued_payment_receipt_cannot_send_after_payment_is_held(monkeypatch, hold):
    _ready_mock(monkeypatch)

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row)
        db.add(payment)
        await db.flush()
        delivery, created = await enqueue_payment_receipt_notification(db, payment=payment)
        assert created
        if hold == "review":
            payment.metadata_json = {"pilot_contract_payment_review_required": "contract_stale"}
        elif hold == "expiry":
            payment.metadata_json = {"checkout_expiration_requires_review": True}
        elif hold == "refund_queued":
            payment.refund_credit_eligibility_status = "refund_queued"
        else:
            payment.status = "refunded"
        with pytest.raises(ValueError, match="receipt"):
            await enqueue_payment_receipt_notification(db, payment=payment)
        with pytest.raises(ValueError, match="receipt"):
            await _render_delivery(db, delivery=delivery, buyer=buyer,
                preference_url="https://otdzen.example/preferences")

    asyncio.run(scenario(check))


@pytest.mark.parametrize("hold", ["review", "expiry", "refund_queued", "refunded"])
def test_pilot_approval_and_progress_notices_cannot_send_after_payment_hold(monkeypatch, hold):
    _ready_mock(monkeypatch)

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row)
        db.add(payment)
        await db.flush()
        row.payment_id = payment.id
        run = AutopilotOutreachRun(buyer_id=buyer.id, vehicle_request_id=request.id,
            activation_request_id=row.activation_request_id, preflight_report_id=1,
            status="sent", idempotency_key=f"pilot-notice-{hold}",
            side_effect_counts_json={"dispatches_sent": 1})
        db.add(run)
        await db.flush()
        gate = ApprovalGate(buyer_id=buyer.id, vehicle_request_id=request.id,
            gate_type=GateType.OTHER, summary="Pilot approval", status=GateStatus.PENDING,
            metadata_json={"outreach_run_id": run.id})
        db.add(gate)
        await db.flush()
        approval, _ = await enqueue_pending_approval_notification(db, approval_gate=gate)
        progress, _ = await enqueue_run_completion_notification(db, outreach_run=run)
        for delivery in (approval, progress):
            rendered = await _render_delivery(db, delivery=delivery, buyer=buyer,
                preference_url="https://otdzen.example/preferences")
            assert rendered.subject
        if hold == "review":
            payment.metadata_json = {"pilot_contract_payment_review_required": "contract_stale"}
        elif hold == "expiry":
            payment.metadata_json = {"checkout_expiration_requires_review": True}
        elif hold == "refund_queued":
            payment.refund_credit_eligibility_status = "refund_queued"
        else:
            payment.status = "refunded"
        for delivery in (approval, progress):
            with pytest.raises(ValueError, match="pilot payment"):
                await _render_delivery(db, delivery=delivery, buyer=buyer,
                    preference_url="https://otdzen.example/preferences")

    asyncio.run(scenario(check))


@pytest.mark.parametrize("hold", ["review", "expiry", "refund_queued", "refunded"])
def test_pilot_purchase_grant_revokes_on_payment_hold(monkeypatch, hold):
    _ready_mock(monkeypatch)

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row)
        db.add(payment)
        await db.flush()
        await synchronize_payment(db, row)
        grant = (await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalar_one()
        assert await grant_is_paid(db, grant)
        if hold == "review":
            payment.metadata_json = {"pilot_contract_payment_review_required": "contract_stale"}
        elif hold == "expiry":
            payment.metadata_json = {"checkout_expiration_requires_review": True}
        elif hold == "refund_queued":
            payment.refund_credit_eligibility_status = "refund_queued"
        else:
            payment.status = "refunded"
        assert not await grant_is_paid(db, grant)
        await synchronize_payment(db, row)
        assert grant.entitlement_status == "revoked"

    asyncio.run(scenario(check))


def test_paid_contract_stays_eligible_after_catalog_change_and_late_webhook(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row, metadata={"pilot_engagement_id": row.id,
            "pilot_contract": row.contract_snapshot, "pilot_contract_sha256": digest(row.contract_snapshot)})
        db.add(payment)
        await db.flush()
        bumped = {**contract(), "version": "next-contract-version"}
        monkeypatch.setattr("services.pilot.lifecycle.contract", lambda: bumped)
        assert (await payment_gate_summary_for_db(db, payment))["eligible_for_live_outreach"] is True
        event = {"id": "evt_late_review", "type": "payment_intent.succeeded", "livemode": False,
            "data": {"object": {"object": "payment_intent", "id": payment.payment_intent_id,
                "status": "succeeded", "amount": 9900, "amount_received": 9900, "currency": "usd",
                "metadata": {"activation_payment_id": str(payment.id),
                    "activation_request_id": str(payment.activation_request_id),
                    "vehicle_request_id": str(payment.vehicle_request_id),
                    "buyer_id": str(payment.buyer_id),
                    "beta_policy_version": payment.beta_policy_version}}}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, event)
        assert result["processed"] is True
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert (await payment_gate_summary_for_db(db, payment))["eligible_for_live_outreach"] is True
    asyncio.run(scenario(check))


def test_stale_unpaid_contract_can_be_reaccepted_and_checked_out(monkeypatch):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        stale = dict(row.contract_snapshot)
        stale["version"] = "old-version"
        row.contract_snapshot = stale
        row.contract_version = "old-version"
        row.authorized_at = utc_now()
        row.authorized_dealer_ids = [1]
        fresh = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        assert fresh.id == row.id
        assert fresh.contract_snapshot == contract()
        assert fresh.contract_version == contract()["version"]
        assert fresh.authorized_at is None and fresh.authorized_dealer_ids == []
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        checkout = await create_autopilot_activation_checkout(db, activation=activation)
        assert checkout["checkout_available"] is True
    asyncio.run(scenario(check))


def test_mock_checkout_renewal_uses_new_references_and_releases_reservation(monkeypatch):
    _ready_mock(monkeypatch)
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        first = await create_autopilot_activation_checkout(db, activation=activation)
        payment = first["payment"]
        old_session, old_intent = payment.checkout_session_id, payment.payment_intent_id
        # A checkout written before mock generation counters existed must also renew.
        payment.metadata_json = {key: value for key, value in payment.metadata_json.items()
            if key != "mock_checkout_generation"}
        assert row.active_slot == 1 and row.payment_id == payment.id
        request.radius_miles = 999
        blocked = await create_autopilot_activation_checkout(db, activation=activation)
        assert blocked["checkout_available"] is False
        assert row.active_slot is None and row.payment_id is None
        assert payment.checkout_session_id is None and payment.payment_intent_id is None
        assert payment.checkout_url is None
        assert old_session in payment.metadata_json["invalidated_checkout_session_ids"]
        assert old_intent in payment.metadata_json["invalidated_payment_intent_ids"]
        request.radius_miles = 100
        second = await create_autopilot_activation_checkout(db, activation=activation)
        assert second["checkout_available"] is True
        assert payment.checkout_session_id != old_session
        assert payment.payment_intent_id != old_intent
        assert payment.checkout_session_id not in payment.metadata_json["invalidated_checkout_session_ids"]
        assert payment.payment_intent_id not in payment.metadata_json["invalidated_payment_intent_ids"]
    asyncio.run(scenario(check))


@pytest.mark.parametrize("observed_status", ["expired", "complete", "open"])
def test_expiration_reconciles_provider_state_and_audits_unresolved(monkeypatch, observed_status):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_SECRET_KEY", "sk_test_mocked")
    monkeypatch.setenv("OTDZEN_STRIPE_AUTOPILOT_PRICE_ID", "price_mocked")
    calls = []
    def fake_urlopen(req, timeout):
        calls.append((req.get_method(), req.full_url))
        if req.get_method() == "POST":
            raise RuntimeError("already expired or failed")
        response = Mock()
        response.read.return_value = json.dumps({"object": "checkout.session", "id": "cs_test_old", "status": observed_status}).encode()
        context = Mock()
        context.__enter__ = Mock(return_value=response)
        context.__exit__ = Mock(return_value=False)
        return context
    monkeypatch.setattr("services.billing.autopilot_activation.request.urlopen", fake_urlopen)
    async def check(db, buyer, request, _factory):
        activation = AutopilotActivationRequest(buyer_id=buyer.id, vehicle_request_id=request.id, status="requested")
        db.add(activation)
        await db.flush()
        payment = AutopilotActivationPayment(activation_request_id=activation.id, buyer_id=buyer.id,
            vehicle_request_id=request.id, idempotency_key="expiration-review", provider="stripe",
            status="checkout_created", mode="test", amount_cents=9900, currency="usd")
        payment.checkout_session_id = "cs_test_old"
        payment.payment_intent_id = "pi_test_old"
        payment.checkout_url = "https://checkout.stripe.test/old"
        payment.metadata_json = {"checkout_expiration_requires_review": True,
            "checkout_expiration_review_status": "unknown"}
        db.add(payment)
        await db.flush()
        await create_autopilot_activation_checkout(db, activation=activation)
        assert [method for method, _ in calls] == ["POST", "GET"]
        if observed_status == "expired":
            assert payment.status == "expired"
            assert not payment.metadata_json.get("checkout_expiration_requires_review")
        else:
            assert payment.status == "checkout_created"
            assert payment.metadata_json.get("checkout_expiration_requires_review") is True
            assert (await payment_gate_summary_for_db(db, payment))["checkout_expiration_requires_review"] is True
            events = (await db.execute(select(AuditEvent).where(
                AuditEvent.event_type == "autopilot.checkout_expiration_requires_review"))).scalars().all()
            assert len(events) == 1
            assert events[0].payload_json["provider_status"] == observed_status
    asyncio.run(scenario(check))


def test_review_paid_payment_never_grants_benefits_or_starts_delivery(monkeypatch):
    async def check(db, buyer, request, factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row, metadata={"pilot_contract_payment_review_required": "contract_stale"})
        db.add(payment)
        await db.flush()
        row.authorized_at = utc_now()
        await synchronize_payment(db, row)
        assert row.status != "collecting" and row.started_at is None
        assert not (await db.execute(select(Purchase).where(Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        assert payment_event_payload(payment)["eligible_for_live_outreach"] is False
        row.status = "collecting"
        row.collection_due_at = utc_now() - timedelta(seconds=1)
        row.delivery_due_at = utc_now() + timedelta(days=1)
        await db.commit()
        await run_pilot_delivery_iteration(db)
        assert row.status != "countering"
        await cancel(db, row)
        assert row.cancelled_at is not None
        assert not (await db.execute(select(Purchase).where(Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
    asyncio.run(scenario(check))


def test_review_paid_dispatch_executor_blocks_before_send():
    import test_autopilot_dispatch_executor as fixture
    async def check():
        engine, factory = await fixture._session_factory()
        try:
            async with factory() as db:
                ids = await fixture._seed_approved_run(db)
                payment = await db.get(AutopilotActivationPayment, ids["payment_id"])
                payment.metadata_json = {"pilot_contract_payment_review_required": "contract_stale"}
                await db.commit()
                transport = fixture.StubEmailTransport()
                with pytest.raises(fixture.AutopilotDispatchBlocked, match="pilot_contract_payment_review_required"):
                    await fixture.execute_autopilot_stub_dispatch(db,
                        outreach_run_id=ids["run_id"], target_envelope_id=ids["envelope_id"],
                        transport=transport, kill_switch_enabled=lambda: False)
                assert transport.sent_requests == []
        finally:
            await engine.dispose()
    asyncio.run(check())


def test_operator_activation_list_exposes_refund_review(monkeypatch):
    from services.api.main import serialize_autopilot_activation_list_item
    async def check(db, buyer, request, _factory):
        activation = AutopilotActivationRequest(buyer_id=buyer.id, vehicle_request_id=request.id, status="requested")
        db.add(activation)
        await db.flush()
        payment = AutopilotActivationPayment(activation_request_id=activation.id, buyer_id=buyer.id,
            vehicle_request_id=request.id, idempotency_key="operator-review", provider="stripe",
            status="paid", mode="test", amount_cents=9900, currency="usd",
            metadata_json={"pilot_contract_payment_review_required": "stale_contract"})
        db.add(payment)
        await db.flush()
        listed = await serialize_autopilot_activation_list_item(db, activation)
        assert listed.payment_gate.pilot_contract_payment_review_required is True
        assert listed.payment_gate.eligible_for_live_outreach is False
    asyncio.run(scenario(check))


def test_review_paid_payment_excluded_from_refund_eligibility_summary():
    import test_autopilot_dispatch_executor as fixture
    from services.analytics.autopilot_outcomes import build_autopilot_quote_yield_summary
    async def check():
        engine, factory = await fixture._session_factory()
        try:
            async with factory() as db:
                ids = await fixture._seed_approved_run(db)
                payment = await db.get(AutopilotActivationPayment, ids["payment_id"])
                payment.refund_or_credit_window_ends_at = utc_now() - timedelta(hours=1)
                payment.metadata_json = {"pilot_contract_payment_review_required": "stale_contract"}
                target = await db.get(fixture.AutopilotDealerTarget, ids["target_id"])
                target.outreach_sent_at = utc_now() - timedelta(hours=80)
                await db.commit()
                summary = await build_autopilot_quote_yield_summary(db)
                assert summary["dealer_targets_attempted"] >= 1
                assert summary["refund_or_credit_eligible_count"] == 0
                assert ids["payment_id"] not in summary["refund_or_credit_eligible_payment_ids"]
        finally:
            await engine.dispose()
    asyncio.run(check())


def test_distinct_deliveries_of_same_charge_emit_one_refund_review_audit(monkeypatch):
    import hashlib
    import hmac
    import time
    from test_autopilot_activation_queue import _buyer_headers, _client, _run_with_db, _seed_ready_context
    secret = "whsec_review_duplicate"
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", secret)
    async def check(factory):
        client = _client()
        response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert response.status_code == 200
        async with factory() as db:
            payment = (await db.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.checkout_session_id = "cs_test_review_duplicate"
            payment.payment_intent_id = "pi_test_review_duplicate"
            payment.status = "checkout_created"
            payment.mode = "test"
            await db.commit()
            metadata = {"activation_payment_id": str(payment.id),
                "activation_request_id": str(payment.activation_request_id),
                "vehicle_request_id": str(payment.vehicle_request_id),
                "buyer_id": str(payment.buyer_id),
                "beta_policy_version": payment.beta_policy_version}
        for event_id in ("evt_review_duplicate_1", "evt_review_duplicate_2"):
            event = {"id": event_id, "type": "checkout.session.completed", "livemode": False,
                "data": {"object": {"object": "checkout.session", "id": "cs_test_review_duplicate",
                    "mode": "payment", "payment_status": "paid", "payment_intent": "pi_test_review_duplicate",
                    "amount_total": 9900, "currency": "usd", "metadata": metadata}}}
            body = json.dumps(event, separators=(",", ":")).encode()
            stamp = int(time.time())
            sig = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
            response = client.post("/api/webhooks/stripe/autopilot-activation", content=body,
                headers={"Stripe-Signature": f"t={stamp},v1={sig}", "content-type": "application/json"})
            assert response.status_code == 200, response.text
        async with factory() as db:
            reviews = (await db.execute(select(AuditEvent).where(
                AuditEvent.event_type == "autopilot.activation_payment_refund_review_required"))).scalars().all()
            assert len(reviews) == 1
    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, check))


def test_replacement_checkout_without_initial_payment_intent_accepts_paid_webhook(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_SECRET_KEY", "sk_test_mocked")
    monkeypatch.setenv("OTDZEN_STRIPE_AUTOPILOT_PRICE_ID", "price_mocked")
    async def ready(_db):
        return []
    monkeypatch.setattr("services.pilot.lifecycle.launch_blockers", ready)
    sessions = iter((
        {"object": "checkout.session", "id": "cs_test_first", "url": "https://checkout.stripe.com/first",
            "mode": "payment", "livemode": False, "status": "open", "payment_status": "unpaid",
            "amount_total": 9900, "currency": "usd", "payment_intent": "pi_test_first"},
        {"object": "checkout.session", "id": "cs_test_second", "url": "https://checkout.stripe.com/second",
            "mode": "payment", "livemode": False, "status": "open", "payment_status": "unpaid",
            "amount_total": 9900, "currency": "usd", "payment_intent": None},
    ))
    monkeypatch.setattr("services.billing.autopilot_activation._create_stripe_checkout_session",
        lambda **_kwargs: next(sessions))
    monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
        lambda *_args: "expired")
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        first = await create_autopilot_activation_checkout(db, activation=activation)
        payment = first["payment"]
        assert payment.payment_intent_id == "pi_test_first"
        request.radius_miles = 999
        await create_autopilot_activation_checkout(db, activation=activation)
        request.radius_miles = 100
        second = await create_autopilot_activation_checkout(db, activation=activation)
        assert second["checkout_available"] is True
        assert payment.checkout_session_id == "cs_test_second"
        assert payment.payment_intent_id is None
        event = {"id": "evt_second_paid", "type": "checkout.session.completed", "livemode": False,
            "data": {"object": {"object": "checkout.session", "id": "cs_test_second",
                "mode": "payment", "payment_status": "paid", "payment_intent": "pi_test_second",
                "amount_total": 9900, "currency": "usd",
                "metadata": {"activation_payment_id": str(payment.id),
                    "activation_request_id": str(payment.activation_request_id),
                    "vehicle_request_id": str(payment.vehicle_request_id),
                    "buyer_id": str(payment.buyer_id),
                    "beta_policy_version": payment.beta_policy_version}}}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, event)
        assert result["processed"] is True and payment.status == "paid"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
    asyncio.run(scenario(check))


def test_review_paid_event_payload_not_eligible():
    payment = AutopilotActivationPayment(id=99, activation_request_id=1, buyer_id=1,
        vehicle_request_id=1, provider="stripe", status="paid", mode="test",
        amount_cents=9900, currency="usd", idempotency_key="flagged-event",
        metadata_json={"pilot_contract_payment_review_required": "stale_contract"})
    assert payment_event_payload(payment)["eligible_for_live_outreach"] is False


def test_review_paid_worker_pauses_before_countering():
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row, metadata={"pilot_contract_payment_review_required": "stale_contract"})
        db.add(payment)
        await db.flush()
        row.payment_id = payment.id
        row.status = "collecting"
        row.authorized_at = utc_now()
        row.started_at = utc_now() - timedelta(days=1)
        row.collection_due_at = utc_now() - timedelta(seconds=1)
        row.delivery_due_at = utc_now() + timedelta(days=1)
        await db.commit()
        await run_pilot_delivery_iteration(db)
        assert row.status == "paused"
        assert row.exception_code == "pilot_contract_payment_review_required"
    asyncio.run(scenario(check))


def test_review_paid_authorization_and_cancel_skip_automatic_refund():
    from packages.db.models import PilotRefund
    from services.pilot.lifecycle import bind_authorization
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        payment = _payment(row, metadata={"pilot_contract_payment_review_required": "stale_contract"})
        db.add(payment)
        await db.flush()
        row.payment_id = payment.id
        with pytest.raises(PilotBlocked, match="pilot_contract_payment_review_required"):
            await bind_authorization(db, row, 0, [1])
        await cancel(db, row)
        assert row.cancelled_at is not None
        assert (await db.execute(select(PilotRefund))).scalars().all() == []
        assert (await db.execute(select(Purchase).where(Purchase.provider == "autopilot_entitlement_grant"))).scalars().all() == []
    asyncio.run(scenario(check))


def test_review_paid_kickoff_worker_never_calls_executor(monkeypatch):
    import test_autopilot_dispatch_executor as fixture
    import test_pilot_synthetic
    from services.pilot.worker import run_pilot_kickoffs
    calls = []
    async def fake_executor(_db, **kwargs):
        calls.append(kwargs["outreach_run_id"])
    monkeypatch.setattr("services.orchestrator.autopilot_dispatch_executor.execute_autopilot_run", fake_executor)
    async def check():
        engine, factory = await fixture._session_factory()
        try:
            async with factory() as db:
                ids, row, _targets = await test_pilot_synthetic.seed(db, count=1)
                payment = await db.get(AutopilotActivationPayment, ids["payment_id"])
                payment.metadata_json = {"pilot_contract_payment_review_required": "stale_contract"}
                await db.commit()
                await run_pilot_kickoffs(db, transport=fixture.StubEmailTransport())
                assert calls == []
        finally:
            await engine.dispose()
    asyncio.run(check())


@pytest.mark.parametrize("binding", ["missing_snapshot", "wrong_digest"])
def test_paid_contract_binding_mismatch_is_ineligible(binding):
    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request, contract_sha256=digest(contract()), purchase_within_days=30)
        metadata = {"pilot_engagement_id": row.id, "pilot_contract_sha256": digest(row.contract_snapshot)}
        if binding == "wrong_digest":
            metadata["pilot_contract"] = row.contract_snapshot
            metadata["pilot_contract_sha256"] = "0" * 64
        payment = _payment(row, metadata=metadata)
        db.add(payment)
        await db.flush()
        assert (await payment_gate_summary_for_db(db, payment))["eligible_for_live_outreach"] is False
    asyncio.run(scenario(check))
