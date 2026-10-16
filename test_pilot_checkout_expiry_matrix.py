"""Checkout expiry, webhook, and buyer-action matrix; all Stripe calls are mocked."""
import asyncio
import hashlib
import hmac
import json
import time

import pytest
from sqlalchemy import select

from packages.core.enums import FinanceMode
from packages.db.models import AutopilotActivationRequest, AuditEvent, BuyerNotificationDelivery, PilotRefund, Purchase
from services.billing.autopilot_activation import (
    _invalidate_blocked_checkout, apply_stripe_autopilot_activation_webhook_event,
    autopilot_stripe_config, create_autopilot_activation_checkout,
    ensure_autopilot_activation_payment, payment_gate_summary_for_db,
)
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import PilotBlocked, accept_contract, cancel, synchronize_payment
from test_pilot_lifecycle import scenario
from test_pilot_review_followups import _mock_real_checkout, _stripe_event


STATES = ("none", "expire_succeeded", "expire_uncertain_open",
    "expire_uncertain_unknown", "expire_found_complete")
ACTIONS = ("expired", "completed", "completed_duplicate", "completed_unpaid_then_intent",
    "intent_succeeded",
    "async_succeeded", "async_failed", "cancel", "cancel_then_late_paid",
    "reaccept", "retry")


@pytest.mark.parametrize("expiry_state", STATES)
@pytest.mark.parametrize("action", ACTIONS)
def test_checkout_expiry_action_matrix(monkeypatch, expiry_state, action):
    _mock_real_checkout(monkeypatch, [("cs_test_matrix_old", "pi_test_matrix_old"),
        ("cs_test_matrix_new", None)])

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        assert row.active_slot == 1 and payment.checkout_url
        provider_status = {
            "expire_succeeded": "expired", "expire_uncertain_open": "open",
            "expire_uncertain_unknown": "unknown", "expire_found_complete": "complete",
        }.get(expiry_state)
        if provider_status:
            monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
                lambda *_args: provider_status)
            await _invalidate_blocked_checkout(db, payment, autopilot_stripe_config())
        uncertain = expiry_state in {"expire_uncertain_open", "expire_uncertain_unknown", "expire_found_complete"}
        assert payment.status == ("expired" if expiry_state == "expire_succeeded" else "checkout_created")
        assert bool(payment.metadata_json.get("checkout_expiration_requires_review")) == uncertain
        assert row.active_slot == (None if expiry_state == "expire_succeeded" else 1)

        def event(kind, suffix):
            if kind == "expired":
                return _stripe_event(payment, f"evt_matrix_{suffix}", "checkout.session.expired",
                    "cs_test_matrix_old", payment_intent="pi_test_matrix_old")
            if kind == "intent_succeeded":
                return _stripe_event(payment, f"evt_matrix_{suffix}", "payment_intent.succeeded",
                    "pi_test_matrix_old")
            return _stripe_event(payment, f"evt_matrix_{suffix}", "checkout.session.completed",
                "cs_test_matrix_old", payment_intent="pi_test_matrix_old")

        if action == "expired":
            result = await apply_stripe_autopilot_activation_webhook_event(db, event("expired", "expired"))
            assert result["processed"] is True
            assert payment.status == "expired"
            assert not payment.metadata_json.get("checkout_expiration_requires_review")
            assert row.active_slot is None and payment.checkout_session_id is None
        elif action in {"completed", "completed_duplicate", "completed_unpaid_then_intent", "intent_succeeded"}:
            kind = "intent_succeeded" if action == "intent_succeeded" else "completed"
            first = event(kind, "paid")
            if action == "completed_unpaid_then_intent":
                first["data"]["object"]["payment_status"] = "unpaid"
                unpaid = await apply_stripe_autopilot_activation_webhook_event(db, first)
                assert unpaid["processed"] is True
                assert payment.status == ("expired" if expiry_state == "expire_succeeded" else "checkout_created")
                first = event("intent_succeeded", "async_intent_paid")
            result = await apply_stripe_autopilot_activation_webhook_event(db, first)
            assert result["processed"] is True and payment.status == "paid"
            if action == "completed_duplicate":
                duplicate = await apply_stripe_autopilot_activation_webhook_event(db, first)
                assert duplicate["reason"] == "duplicate_event"
                second = await apply_stripe_autopilot_activation_webhook_event(db,
                    event("intent_succeeded", "paid_out_of_order"))
                assert second["processed"] is True
            await synchronize_payment(db, row)
            review = expiry_state != "none"
            assert bool(payment.metadata_json.get("pilot_contract_payment_review_required")) == review
            assert row.active_slot == (None if review else 1)
            assert len((await db.execute(select(Purchase).where(
                Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()) == (0 if review else 1)
        elif action in {"async_succeeded", "async_failed"}:
            # These event names are not handled by the synchronous payment gate.
            unsupported = event("completed", action)
            unsupported["type"] = "checkout.session.async_payment_" + action.removeprefix("async_")
            result = await apply_stripe_autopilot_activation_webhook_event(db, unsupported)
            assert result["processed"] is False and result["reason"] == "unsupported_event"
        elif action in {"cancel", "cancel_then_late_paid"}:
            await cancel(db, row)
            assert row.cancelled_at is not None and row.active_slot is None
            if action == "cancel_then_late_paid":
                result = await apply_stripe_autopilot_activation_webhook_event(db,
                    event("completed", "cancelled_paid"))
                assert result["reason"] == "cancelled_before_outreach_refund_queued"
                assert payment.status == "paid" and payment.payment_intent_id == "pi_test_matrix_old"
                assert not payment.metadata_json.get("pilot_contract_payment_review_required")
                again = await apply_stripe_autopilot_activation_webhook_event(db,
                    event("intent_succeeded", "cancelled_paid_again"))
                assert again["processed"] is True
                await synchronize_payment(db, row)
                assert not (await db.execute(select(Purchase).where(
                    Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        elif action == "reaccept":
            bumped = {**contract(), "version": "matrix-new-terms"}
            monkeypatch.setattr("services.pilot.lifecycle.contract", lambda: bumped)
            if uncertain:
                with pytest.raises(PilotBlocked, match="checkout_expiration_requires_review"):
                    await accept_contract(db, buyer, request,
                        contract_sha256=digest(bumped), purchase_within_days=30)
            else:
                await accept_contract(db, buyer, request,
                    contract_sha256=digest(bumped), purchase_within_days=30)
                assert row.contract_version == "matrix-new-terms"
                assert row.active_slot is None
        elif action == "retry":
            result = await create_autopilot_activation_checkout(db, activation=activation)
            assert result["checkout_available"] is (not uncertain)
            if expiry_state == "expire_succeeded":
                assert payment.checkout_session_id == "cs_test_matrix_new" and row.active_slot == 1
            elif expiry_state == "none":
                assert payment.checkout_session_id == "cs_test_matrix_old" and row.active_slot == 1
            else:
                assert payment.checkout_session_id == "cs_test_matrix_old" and row.active_slot == 1

        refunds = (await db.execute(select(PilotRefund))).scalars().all()
        assert len(refunds) == (1 if action == "cancel_then_late_paid" else 0)
        if refunds:
            assert refunds[0].reason == "cancelled_before_outreach"
            assert refunds[0].provider_payment_intent_id == "pi_test_matrix_old"
        paid_event = action in {"completed", "completed_duplicate", "completed_unpaid_then_intent", "intent_succeeded"}
        if paid_event or action == "cancel_then_late_paid":
            expected_status = "paid"
        elif action == "expired" or (action == "cancel" and not uncertain) or (
                action == "reaccept" and not uncertain) or (
                expiry_state == "expire_succeeded" and action not in {"retry"}):
            expected_status = "expired"
        else:
            expected_status = "checkout_created"
        expected_uncertain = uncertain and action not in {"expired", "cancel_then_late_paid"}
        expected_slot = (1 if (paid_event and expiry_state == "none")
            or action == "retry" or (uncertain and action in {
                "async_succeeded", "async_failed", "reaccept"})
            or (expiry_state == "none" and action in {"async_succeeded", "async_failed"}) else None)
        expected_grants = int(paid_event and expiry_state == "none")
        assert payment.status == expected_status
        assert bool(payment.metadata_json.get("checkout_expiration_requires_review")) == expected_uncertain
        assert bool(payment.metadata_json.get("pilot_contract_payment_review_required")) == (
            paid_event and expiry_state != "none")
        assert row.active_slot == expected_slot
        assert len((await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()) == expected_grants
        gate = await payment_gate_summary_for_db(db, payment)
        exposed = action == "retry" and not uncertain or (
            expiry_state == "none" and action in {"async_succeeded", "async_failed"})
        assert bool(gate["checkout_url"]) == exposed
        assert gate["eligible_for_live_outreach"] is (action in {
            "completed", "completed_duplicate", "completed_unpaid_then_intent", "intent_succeeded"} and expiry_state == "none")

    asyncio.run(scenario(check))


async def _reviewed_payment(db, buyer, request):
    row = await accept_contract(db, buyer, request,
        contract_sha256=digest(contract()), purchase_within_days=30)
    activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
    payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
    await _invalidate_blocked_checkout(db, payment, autopilot_stripe_config())
    result = await apply_stripe_autopilot_activation_webhook_event(db,
        _stripe_event(payment, "evt_review_record_paid", "checkout.session.completed",
            "cs_test_review_record", payment_intent="pi_test_review_record"))
    assert result["refund_review_required"] is True
    return row, payment


def _reviewed_refund_event(event_id, *, charge=False, amount=9900):
    obj = {"object": "charge" if charge else "refund",
        "id": "ch_test_review_record" if charge else "re_test_review_record",
        "payment_intent": "pi_test_review_record", "amount": amount,
        "currency": "usd", "status": "succeeded"}
    if charge:
        obj.update(amount=9900, amount_refunded=amount,
            refunds={"data": [{"id": "re_test_review_record", "amount": 9900}]})
    return {"id": event_id, "type": "charge.refunded" if charge else "refund.updated",
        "livemode": False, "data": {"object": obj}}


@pytest.mark.parametrize("refunds, expected_reference", [
    ([{"id": "re_full", "amount": 9900}], "re_full"),
    ([{"id": "re_partial", "amount": 4900}], None),
    ([{"id": "re_first", "amount": 4900}, {"id": "re_second", "amount": 5000}], None),
    ([], None),
])
def test_reviewed_charge_refund_reference_requires_one_full_refund(
        monkeypatch, refunds, expected_reference):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        _row, payment = await _reviewed_payment(db, buyer, request)
        event = _reviewed_refund_event("evt_charge_reference", charge=True)
        event["data"]["object"]["refunds"] = {"data": refunds}
        result = await apply_stripe_autopilot_activation_webhook_event(db, event)
        assert result["reason"] == "reviewed_refund_confirmed"
        assert payment.status == "refunded"
        recorded = (await db.execute(select(PilotRefund))).scalar_one()
        assert recorded.amount_cents == payment.amount_cents
        assert recorded.provider_refund_id == expected_reference

    asyncio.run(scenario(check))


def test_reviewed_refund_is_durable_visible_renderable_and_never_submitted(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from services.api.pilot import progress
    from services.messaging.buyer_notifications import _render_delivery, _pilot_notice_payment_ready
    from services.pilot.refunds import process_refund
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        for event in (_reviewed_refund_event("evt_review_record_charge", charge=True),
                _reviewed_refund_event("evt_review_record_refund")):
            assert (await apply_stripe_autopilot_activation_webhook_event(db, event))["processed"]
        refund = (await db.execute(select(PilotRefund))).scalar_one()
        delivery = (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalar_one()
        assert refund.status == "succeeded" and refund.provider_refund_id == "re_test_review_record"
        payload = await progress(db, row)
        assert payload["refund_status"] == "succeeded"
        assert payload["refunds"] == [{"reason": "payment_review_refund", "status": "succeeded", "amount_cents": 9900}]
        rendered = await _render_delivery(db, delivery=delivery, buyer=buyer,
            preference_url="https://otdzen.example/preferences")
        assert rendered.subject == "Your OTDZEN refund was issued"
        assert "payment review refund" in rendered.body_text
        with pytest.raises(LookupError, match="refund unavailable"):
            await _render_delivery(db, delivery=delivery, buyer=SimpleNamespace(id=2, legal_name=None),
                preference_url="https://otdzen.example/preferences")
        row.completed_at = payment.refunded_at
        row.completion_reason = "payment_review_refund"
        assert not await _pilot_notice_payment_ready(db, row.activation_request_id, allow_contract_refund=True)
        assert "payment_review_refund" not in row.contract_snapshot["automatic_refunds"]
        await db.commit()
        client = SimpleNamespace(create=AsyncMock(side_effect=AssertionError("no refund POST")),
            retrieve=AsyncMock(side_effect=AssertionError("no refund GET")))
        assert await process_refund(db, refund.id, client=client) == "succeeded"
        client.create.assert_not_called()
        client.retrieve.assert_not_called()
        await cancel(db, row)
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == 1
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1
        assert refund.status == "succeeded"

    asyncio.run(scenario(check))


@pytest.mark.parametrize("charge", [False, True])
def test_partial_reviewed_refund_is_rejected_without_record_or_notice(monkeypatch, charge):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        _row, payment = await _reviewed_payment(db, buyer, request)
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _reviewed_refund_event("evt_review_record_partial", charge=charge, amount=4900))
        assert result["reason"] == "amount_mismatch" and result["processed"] is False
        assert payment.status == "paid" and payment.metadata_json["pilot_contract_payment_review_required"]
        assert not (await db.execute(select(PilotRefund))).scalars().all()
        assert not (await db.execute(select(BuyerNotificationDelivery))).scalars().all()

    asyncio.run(scenario(check))


@pytest.mark.parametrize("mismatch", ["missing", "buyer_id", "vehicle_request_id", "activation_request_id"])
def test_reviewed_refund_does_not_record_for_mismatched_engagement(monkeypatch, mismatch):
    from types import SimpleNamespace
    from services.pilot.refunds import record_reviewed_refund
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        scope = {key: getattr(row, key) for key in ("id", "buyer_id", "vehicle_request_id", "activation_request_id")}
        if mismatch != "missing":
            scope[mismatch] += 1
        candidate = None if mismatch == "missing" else SimpleNamespace(**scope)
        result = await record_reviewed_refund(db, payment, candidate,
            provider_payment_intent_id="pi_test_review_record")
        assert result.refund is None
        assert result.reason == ("engagement_missing" if mismatch == "missing"
            else "engagement_scope_mismatch")
        assert not (await db.execute(select(PilotRefund))).scalars().all()
        assert not (await db.execute(select(BuyerNotificationDelivery))).scalars().all()

    asyncio.run(scenario(check))


def test_reviewed_refund_reuses_existing_row_and_preserves_provider_reference(monkeypatch):
    from services.pilot.refunds import record_reviewed_refund
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        existing = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record", reason="cancelled_before_outreach",
            status="review_required", amount_cents=9900, idempotency_key=f"pilot-refund:{payment.id}",
            failure_code="old_failure")
        db.add(existing)
        await db.flush()
        for reference in ("ch_invalid_refund", "re_test_review_record", "re_other"):
            result = await record_reviewed_refund(db, payment, row,
                provider_payment_intent_id="pi_test_review_record", provider_refund_id=reference)
            assert result.refund is existing and result.reason is None
        assert existing.status == "succeeded" and existing.failure_code is None
        assert existing.provider_refund_id == "re_test_review_record"
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == 1
        assert len((await db.execute(select(BuyerNotificationDelivery))).scalars().all()) == 1

    asyncio.run(scenario(check))


@pytest.mark.parametrize("conflict", ["intent", "refund_reference"])
def test_reviewed_refund_reference_conflict_confirms_payment_without_wrong_notice(monkeypatch, conflict):
    _mock_real_checkout(monkeypatch, [("cs_test_review_record", "pi_test_review_record")])

    async def check(db, buyer, request, _factory):
        row, payment = await _reviewed_payment(db, buyer, request)
        other = PilotRefund(engagement_id=row.id, payment_id=payment.id,
            provider_payment_intent_id="pi_test_review_record" if conflict == "intent" else "pi_other",
            provider_refund_id="re_test_review_record" if conflict == "refund_reference" else None,
            reason="confirmed_duplicate_charge", status="pending", amount_cents=9900,
            idempotency_key="other-refund")
        db.add(other)
        await db.flush()
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _reviewed_refund_event("evt_review_record_conflict"))
        assert result["reason"] == "reviewed_refund_confirmed" and result["processed"]
        assert payment.status == "refunded" and other.status == "pending"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert (await db.execute(select(PilotRefund))).scalar_one() is other
        assert not (await db.execute(select(BuyerNotificationDelivery))).scalars().all()
        audit = (await db.execute(select(AuditEvent).where(
            AuditEvent.event_type == "autopilot.activation_payment_reviewed_refund_confirmed"))).scalar_one()
        assert audit.payload_json["pilot_refund_recorded"] is False
        assert audit.payload_json["pilot_refund_recording_reason"] == "provider_reference_conflict"

    asyncio.run(scenario(check))


def test_reaccept_locks_payment_before_engagement(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_lock_order", "pi_test_lock_order")])

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        await create_autopilot_activation_checkout(db, activation=activation)
        order = []
        execute = db.execute

        async def recording_execute(statement, *args, **kwargs):
            if getattr(statement, "_for_update_arg", None) is not None:
                sql = str(statement)
                if "autopilot_outreach_runs" in sql:
                    order.append("run")
                elif "autopilot_activation_payments" in sql:
                    order.append("payment")
                elif "pilot_engagements" in sql:
                    order.append("engagement")
                elif "vehicle_requests" in sql:
                    order.append("vehicle")
            return await execute(statement, *args, **kwargs)

        db.execute = recording_execute
        bumped = {**contract(), "version": "lock-order-terms"}
        monkeypatch.setattr("services.pilot.lifecycle.contract", lambda: bumped)
        await accept_contract(db, buyer, request,
            contract_sha256=digest(bumped), purchase_within_days=30)
        assert all(name in order for name in ("run", "payment", "engagement", "vehicle"))
        assert [order.index(name) for name in ("run", "payment", "engagement", "vehicle")] == sorted(
            order.index(name) for name in ("run", "payment", "engagement", "vehicle")), order

    asyncio.run(scenario(check))


def test_checkout_creation_locks_run_payment_engagement_in_order(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_create_order", "pi_test_create_order")])

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        await ensure_autopilot_activation_payment(db, activation=activation)
        order = []
        execute = db.execute

        async def recording_execute(statement, *args, **kwargs):
            if getattr(statement, "_for_update_arg", None) is not None:
                sql = str(statement)
                if "autopilot_outreach_runs" in sql:
                    order.append("run")
                elif "autopilot_activation_payments" in sql:
                    order.append("payment")
                elif "pilot_engagements" in sql:
                    order.append("engagement")
            return await execute(statement, *args, **kwargs)

        db.execute = recording_execute
        await create_autopilot_activation_checkout(db, activation=activation)
        assert order[:2] == ["run", "payment"], order
        assert order.index("payment") < order.index("engagement"), order

    asyncio.run(scenario(check))


@pytest.mark.parametrize("expiry_state", STATES)
@pytest.mark.parametrize("refund_event,refund_status", [
    ("charge.refunded", "succeeded"),
    ("refund.succeeded", "succeeded"),
    ("refund.updated", "succeeded"),
    ("refund.updated", "pending"),
    ("refund.updated", "failed"),
])
def test_refund_event_expiry_matrix(monkeypatch, expiry_state, refund_event, refund_status):
    _mock_real_checkout(monkeypatch, [("cs_test_refund_matrix", "pi_test_refund_matrix")])

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        provider_status = {
            "expire_succeeded": "expired", "expire_uncertain_open": "open",
            "expire_uncertain_unknown": "unknown", "expire_found_complete": "complete",
        }.get(expiry_state)
        if provider_status:
            monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
                lambda *_args: provider_status)
            await _invalidate_blocked_checkout(db, payment, autopilot_stripe_config())
        paid = await apply_stripe_autopilot_activation_webhook_event(db,
            _stripe_event(payment, f"evt_refund_paid_{expiry_state}_{refund_event}_{refund_status}",
                "checkout.session.completed", "cs_test_refund_matrix",
                payment_intent="pi_test_refund_matrix"))
        assert paid["processed"] is True and payment.status == "paid"
        await synchronize_payment(db, row)
        review = expiry_state != "none"
        assert bool(payment.metadata_json.get("pilot_contract_payment_review_required")) == review
        obj = {"object": "charge" if refund_event == "charge.refunded" else "refund",
            "id": "ch_test_refund_matrix" if refund_event == "charge.refunded" else "re_test_refund_matrix",
            "payment_intent": "pi_test_refund_matrix", "amount": 9900,
            "currency": "usd", "status": refund_status}
        if refund_event == "charge.refunded":
            obj["amount_refunded"] = 9900
            obj["refunds"] = {"data": [{"id": "re_test_refund_matrix", "amount": 9900}]}
        event = {"id": f"evt_refund_{expiry_state}_{refund_event}_{refund_status}",
            "type": refund_event, "livemode": False, "data": {"object": obj}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, event)
        assert result["processed"] is True
        succeeded = refund_status == "succeeded"
        await synchronize_payment(db, row)
        assert payment.status == ("refunded" if succeeded else "paid")
        assert bool(payment.refunded_at) == succeeded
        assert bool(payment.metadata_json.get("pilot_contract_payment_review_required")) == (review and not succeeded)
        assert bool(payment.metadata_json.get("checkout_expiration_requires_review")) == (
            review and expiry_state != "expire_succeeded" and not succeeded)
        assert row.active_slot == (1 if expiry_state == "none" and not succeeded else None)
        if succeeded:
            assert row.status == "paused" and row.exception_code == "activation_payment_revoked"
        refunds = (await db.execute(select(PilotRefund))).scalars().all()
        notices = (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()
        assert len(refunds) == len(notices) == int(review and succeeded)
        if refunds:
            refund = refunds[0]
            assert (refund.reason, refund.status, refund.amount_cents) == ("payment_review_refund", "succeeded", 9900)
            assert (refund.payment_id, refund.engagement_id) == (payment.id, row.id)
            assert refund.provider_payment_intent_id == "pi_test_refund_matrix"
            assert refund.provider_refund_id == "re_test_refund_matrix"
            assert refund.idempotency_key == f"pilot-refund:{payment.id}"
            assert notices[0].buyer_id == payment.buyer_id
            assert notices[0].source_entity_id == str(refund.id)
        grants = (await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        assert len(grants) == (1 if expiry_state == "none" else 0)
        if grants:
            assert grants[0].entitlement_status == ("revoked" if succeeded else "active")
        assert not (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "payment_receipt"))).scalars().all()
        gate = await payment_gate_summary_for_db(db, payment)
        assert gate["checkout_url"] is None
        assert gate["eligible_for_live_outreach"] is (expiry_state == "none" and not succeeded)
        audits = (await db.execute(select(AuditEvent).where(
            AuditEvent.event_type == "autopilot.activation_payment_reviewed_refund_confirmed"))).scalars().all()
        assert len(audits) == (1 if review and succeeded else 0)
        if audits:
            assert audits[0].payload_json["pilot_refund_recorded"] is True
            assert audits[0].payload_json["pilot_refund_id"] == refunds[0].id
        replay = await apply_stripe_autopilot_activation_webhook_event(db, event)
        assert replay["reason"] == "duplicate_event"
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == len(refunds)
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == len(notices)
        assert len((await db.execute(select(AuditEvent).where(
            AuditEvent.event_type == "autopilot.activation_payment_reviewed_refund_confirmed"))).scalars().all()) == len(audits)

    asyncio.run(scenario(check))


def test_reviewed_refund_can_match_a_charge_when_stripe_omits_nullable_intent(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_charge_only", "pi_test_charge_only")])

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        await _invalidate_blocked_checkout(db, payment, autopilot_stripe_config())
        paid = _stripe_event(payment, "evt_charge_only_paid", "payment_intent.succeeded",
            "pi_test_charge_only")
        paid["data"]["object"]["latest_charge"] = "ch_test_charge_only"
        assert (await apply_stripe_autopilot_activation_webhook_event(db, paid))["processed"]
        assert payment.metadata_json.get("pilot_contract_payment_review_required")
        assert payment.refund_credit_basis_json["provider_charge_id"] == "ch_test_charge_only"
        refund = {"id": "evt_charge_only_refund", "type": "refund.updated", "livemode": False,
            "data": {"object": {"object": "refund", "id": "re_test_charge_only",
                "charge": "ch_test_charge_only", "payment_intent": None,
                "amount": 9900, "currency": "usd", "status": "succeeded"}}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, refund)
        assert result["reason"] == "reviewed_refund_confirmed"
        assert payment.status == "refunded" and payment.refunded_at
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert row.active_slot is None
        recorded = (await db.execute(select(PilotRefund))).scalar_one()
        assert recorded.provider_payment_intent_id == "pi_test_charge_only"
        assert recorded.provider_refund_id == "re_test_charge_only"
        assert recorded.status == "succeeded"

    asyncio.run(scenario(check))


def test_repeated_late_charge_after_refund_does_not_restore_review(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_refunded_late", "pi_test_refunded_late")])

    async def check(db, buyer, request, _factory):
        row = await accept_contract(db, buyer, request,
            contract_sha256=digest(contract()), purchase_within_days=30)
        activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
        payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
        monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
            lambda *_args: "open")
        await cancel(db, row)
        first = _stripe_event(payment, "evt_refunded_late_first", "checkout.session.completed",
            "cs_test_refunded_late", payment_intent="pi_test_refunded_late")
        assert (await apply_stripe_autopilot_activation_webhook_event(db, first))["reason"] == (
            "cancelled_before_outreach_refund_queued")
        payment.status = "refunded"  # Simulate a confirmed refund without calling Stripe.
        repeated = _stripe_event(payment, "evt_refunded_late_repeated", "payment_intent.succeeded",
            "pi_test_refunded_late")
        result = await apply_stripe_autopilot_activation_webhook_event(db, repeated)
        assert result["reason"] == "refunded_charge_duplicate_ignored"
        assert payment.status == "refunded"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == 1

    asyncio.run(scenario(check))


async def _scope_checkout(db, buyer, request):
    row = await accept_contract(db, buyer, request,
        contract_sha256=digest(contract()), purchase_within_days=30)
    activation = await db.get(AutopilotActivationRequest, row.activation_request_id)
    payment = (await create_autopilot_activation_checkout(db, activation=activation))["payment"]
    return row, payment


def _scope_paid_event(payment, event_kind, event_id):
    event = _stripe_event(payment, event_id, event_kind,
        "cs_test_scope" if event_kind == "checkout.session.completed" else "pi_test_scope",
        payment_intent="pi_test_scope")
    if event_kind == "payment_intent.succeeded":
        event["data"]["object"]["latest_charge"] = "ch_test_scope"
    return event


@pytest.mark.parametrize("event_kind", ["checkout.session.completed", "payment_intent.succeeded"])
@pytest.mark.parametrize("field,value", [
    ("trim", "XLE"), ("radius_miles", 200), ("walk_away_otd", 37000),
    ("finance_mode", FinanceMode.FINANCE), ("search_city", "Dallas"),
])
def test_scope_edit_during_checkout_holds_payment_for_refund_review(monkeypatch, event_kind, field, value):
    from services.messaging.buyer_notifications import enqueue_payment_receipt_notification
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        setattr(request, field, value)
        first = _scope_paid_event(payment, event_kind, "evt_scope_paid")
        result = await apply_stripe_autopilot_activation_webhook_event(db, first)
        assert result["reason"] == "pilot_scope_changed_during_checkout_refund_review"
        assert result["refund_review_required"] is True
        assert payment.status == "paid" and payment.checkout_url is None
        assert payment.metadata_json["pilot_contract_payment_review_required"] == "pilot_scope_changed_during_checkout"
        assert payment.refund_credit_eligibility_status == "operator_refund_review_required"
        assert row.active_slot is None
        if event_kind == "payment_intent.succeeded":
            assert payment.refund_credit_basis_json["provider_charge_id"] == "ch_test_scope"
        assert (await apply_stripe_autopilot_activation_webhook_event(db, first))["reason"] == "duplicate_event"
        repeated = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "payment_intent.succeeded", "evt_scope_paid_again"))
        assert repeated["reason"] == "refund_review_already_required"
        assert payment.refund_credit_basis_json["provider_charge_id"] == "ch_test_scope"
        await synchronize_payment(db, row)
        assert (row.status, row.exception_code) == ("paused", "pilot_contract_payment_review_required")
        assert not (await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        assert not (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "payment_receipt"))).scalars().all()
        with pytest.raises(ValueError, match="settled, unheld"):
            await enqueue_payment_receipt_notification(db, payment=payment)
        assert not (await payment_gate_summary_for_db(db, payment))["eligible_for_live_outreach"]

    asyncio.run(scenario(check))


@pytest.mark.parametrize("event_kind", ["checkout.session.completed", "payment_intent.succeeded"])
@pytest.mark.parametrize("change", ["revert", "notes", "legacy"])
def test_unchanged_scope_and_non_scope_edits_still_accept_payment(monkeypatch, event_kind, change):
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        if change == "revert":
            original = request.trim
            request.trim = "XLE"
            await db.flush()
            request.trim = original
        elif change == "notes":
            request.notes = "Buyer notes do not change purchased scope"
        else:
            payment.metadata_json = {key: value for key, value in payment.metadata_json.items() if key != "pilot_scope"}
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, event_kind, "evt_scope_valid"))
        assert result["reason"] == "status_changed" and payment.status == "paid"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        await synchronize_payment(db, row)
        assert row.active_slot == 1 and row.status == "awaiting_authorization"
        assert len((await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()) == 1

    asyncio.run(scenario(check))


@pytest.mark.parametrize("event_kind", ["checkout.session.completed", "payment_intent.succeeded"])
def test_scope_edits_after_valid_payment_do_not_create_a_new_review(monkeypatch, event_kind):
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "checkout.session.completed", "evt_scope_already_paid"))
        await synchronize_payment(db, row)
        request.trim = "XLE"
        await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, event_kind, "evt_scope_after_paid"))
        await synchronize_payment(db, row)
        assert payment.status == "paid" and not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert len((await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()) == 1

    asyncio.run(scenario(check))


@pytest.mark.parametrize("event_kind", ["checkout.session.completed", "payment_intent.succeeded"])
def test_cancelled_checkout_scope_edit_keeps_automatic_refund_path(monkeypatch, event_kind):
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        await cancel(db, row)
        request.trim = "XLE"
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, event_kind, "evt_scope_cancelled_paid"))
        assert result["reason"] == "cancelled_before_outreach_refund_queued"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert (await db.execute(select(PilotRefund))).scalar_one().reason == "cancelled_before_outreach"

    asyncio.run(scenario(check))


def test_paid_scope_check_refreshes_cached_request_and_locks_after_payment_and_engagement(monkeypatch):
    from sqlalchemy import event
    from packages.db.models import VehicleRequest
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, factory):
        row, payment = await _scope_checkout(db, buyer, request)
        await db.commit()
        async with factory() as editor:
            edited = await editor.get(VehicleRequest, request.id)
            edited.trim = "XLE"
            await editor.commit()
        assert request.trim == "LE"  # This session still has its earlier identity-map value.
        order = []

        def record_lock(state):
            statement = state.statement
            if getattr(statement, "_for_update_arg", None) is not None:
                sql = str(statement)
                for table in ("autopilot_activation_payments", "pilot_engagements", "vehicle_requests"):
                    if table in sql:
                        order.append(table)
                        if table == "vehicle_requests":
                            assert statement.get_execution_options().get("populate_existing") is True
                        break

        event.listen(db.sync_session, "do_orm_execute", record_lock)
        try:
            result = await apply_stripe_autopilot_activation_webhook_event(db,
                _scope_paid_event(payment, "checkout.session.completed", "evt_scope_refresh"))
        finally:
            event.remove(db.sync_session, "do_orm_execute", record_lock)
        assert result["refund_review_required"] is True and request.trim == "XLE"
        expected = ["autopilot_activation_payments", "pilot_engagements", "vehicle_requests"]
        assert [order.index(table) for table in expected] == sorted(order.index(table) for table in expected), order

    asyncio.run(scenario(check))


def test_checkout_scope_metadata_must_match_engagement_even_when_request_is_unchanged(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        payment.metadata_json = {**payment.metadata_json,
            "pilot_scope": {**payment.metadata_json["pilot_scope"], "trim": "XLE"}}
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "checkout.session.completed", "evt_scope_metadata"))
        assert result["reason"] == "pilot_scope_changed_during_checkout_refund_review"
        assert row.active_slot is None

    asyncio.run(scenario(check))


def test_scope_hold_refund_uses_merged_reviewed_refund_record_and_notice(monkeypatch):
    from services.api.pilot import progress
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        request.trim = "XLE"
        held = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "checkout.session.completed", "evt_scope_refund_paid"))
        assert held["reason"] == "pilot_scope_changed_during_checkout_refund_review"
        event = {"id": "evt_scope_refund_confirmed", "type": "refund.updated", "livemode": False,
            "data": {"object": {"id": "re_test_scope", "object": "refund", "status": "succeeded",
                "payment_intent": "pi_test_scope", "amount": 9900, "currency": "usd"}}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, event)
        assert result["reason"] == "reviewed_refund_confirmed" and result["processed"] is True
        assert payment.status == "refunded"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        refund = (await db.execute(select(PilotRefund))).scalar_one()
        assert (refund.reason, refund.status) == ("payment_review_refund", "succeeded")
        assert (refund.payment_id, refund.engagement_id) == (payment.id, row.id)
        assert refund.provider_refund_id == "re_test_scope"
        notice = (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalar_one()
        assert notice.buyer_id == buyer.id and notice.source_entity_id == str(refund.id)
        assert (await progress(db, row))["refund_status"] == "succeeded"
        assert (await apply_stripe_autopilot_activation_webhook_event(db, event))["reason"] == "duplicate_event"
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == 1
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1
        assert not (await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()

    asyncio.run(scenario(check))


@pytest.mark.parametrize("late_order", [
    ("checkout.session.completed", "payment_intent.succeeded"),
    ("payment_intent.succeeded", "checkout.session.completed"),
])
def test_scope_refund_late_paid_events_do_not_restore_review_or_audit(monkeypatch, late_order):
    from packages.db.database import get_db
    from services.api.main import app
    from test_autopilot_activation_queue import _client

    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])
    secret = "whsec_test_scope_refund"
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", secret)

    async def check(db, buyer, request, factory):
        row, payment = await _scope_checkout(db, buyer, request)
        request.trim = "XLE"
        held = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "checkout.session.completed", "evt_scope_hold"))
        assert held["reason"] == "pilot_scope_changed_during_checkout_refund_review"
        refund_event = {"id": "evt_scope_refund", "type": "refund.updated", "livemode": False,
            "data": {"object": {"id": "re_test_scope", "object": "refund", "status": "succeeded",
                "payment_intent": "pi_test_scope", "amount": 9900, "currency": "usd"}}}
        assert (await apply_stripe_autopilot_activation_webhook_event(db, refund_event))["reason"] == (
            "reviewed_refund_confirmed")
        assert payment.status == "refunded"
        assert payment.refund_credit_eligibility_status == "refunded"
        await db.commit()

        async def override_db():
            async with factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_db
        try:
            client = _client()
            for index, event_kind in enumerate(late_order):
                event = _scope_paid_event(payment, event_kind, f"evt_scope_late_{index}")
                body = json.dumps(event, separators=(",", ":")).encode()
                stamp = int(time.time())
                signature = hmac.new(secret.encode(), f"{stamp}.".encode() + body,
                    hashlib.sha256).hexdigest()
                response = client.post("/api/webhooks/stripe/autopilot-activation", content=body,
                    headers={"Stripe-Signature": f"t={stamp},v1={signature}",
                        "content-type": "application/json"})
                assert response.status_code == 200, response.text
                assert response.json()["reason"] == "refunded_charge_duplicate_ignored"
        finally:
            app.dependency_overrides.clear()

        await db.refresh(payment)
        await db.refresh(row)
        assert payment.status == "refunded"
        assert payment.refund_credit_eligibility_status == "refunded"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")
        assert row.active_slot is None
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == 1
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1
        assert not (await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        assert not (await db.execute(select(AuditEvent).where(
            AuditEvent.event_type == "autopilot.activation_payment_refund_review_required"))).scalars().all()

    asyncio.run(scenario(check))


def test_scope_refund_late_intent_binds_charge_for_nullable_intent_event(monkeypatch):
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        request.trim = "XLE"
        assert (await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "checkout.session.completed", "evt_scope_charge_hold")))[
                "refund_review_required"] is True
        refund = {"id": "evt_scope_charge_refund", "type": "refund.updated", "livemode": False,
            "data": {"object": {"id": "re_test_scope", "object": "refund", "status": "succeeded",
                "payment_intent": "pi_test_scope", "amount": 9900, "currency": "usd"}}}
        assert (await apply_stripe_autopilot_activation_webhook_event(db, refund))["reason"] == (
            "reviewed_refund_confirmed")
        assert payment.refund_credit_basis_json.get("provider_charge_id") is None

        late = _scope_paid_event(payment, "payment_intent.succeeded", "evt_scope_charge_late")
        assert (await apply_stripe_autopilot_activation_webhook_event(db, late))["reason"] == (
            "refunded_charge_duplicate_ignored")
        assert payment.refund_credit_basis_json["provider_charge_id"] == "ch_test_scope"
        assert payment.status == "refunded"
        assert payment.refund_credit_eligibility_status == "refunded"
        assert not payment.metadata_json.get("pilot_contract_payment_review_required")

        charge_only = {"id": "evt_scope_charge_only", "type": "charge.refunded", "livemode": False,
            "data": {"object": {"id": "ch_test_scope", "object": "charge",
                "payment_intent": None, "amount": 9900, "amount_refunded": 9900,
                "currency": "usd"}}}
        result = await apply_stripe_autopilot_activation_webhook_event(db, charge_only)
        assert result["processed"] is True and result["payment"].id == payment.id
        assert payment.status == "refunded"
        assert len((await db.execute(select(PilotRefund))).scalars().all()) == 1
        assert len((await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()) == 1
        assert not (await db.execute(select(Purchase).where(
            Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()

    asyncio.run(scenario(check))


@pytest.mark.parametrize("missing_key", ["purchase_within_days", "new_vehicle"])
def test_legacy_scope_snapshot_missing_required_field_holds_payment(monkeypatch, missing_key):
    _mock_real_checkout(monkeypatch, [("cs_test_scope", "pi_test_scope")])

    async def check(db, buyer, request, _factory):
        row, payment = await _scope_checkout(db, buyer, request)
        row.scope_snapshot = {key: value for key, value in row.scope_snapshot.items()
            if key != missing_key}
        result = await apply_stripe_autopilot_activation_webhook_event(db,
            _scope_paid_event(payment, "checkout.session.completed", "evt_scope_legacy"))
        assert result["reason"] == "pilot_scope_changed_during_checkout_refund_review"
        assert payment.status == "paid"
        assert row.active_slot is None

    asyncio.run(scenario(check))
