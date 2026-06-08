import asyncio
import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from packages.core.enums import ConversationChannel, ConversationState, MessageDirection, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import AutopilotActivationPayment, AutopilotDealerTarget, Conversation, Message, Quote
from services.api.security import reset_rate_limit_store
from services.billing.autopilot_activation import (
    PAYMENT_STATUS_AUTHORIZED,
    PAYMENT_STATUS_CHECKOUT_CREATED,
    PAYMENT_STATUS_CREDIT_ISSUED,
    PAYMENT_STATUS_EXPIRED,
    PAYMENT_STATUS_FAILED,
    PAYMENT_STATUS_PAID,
    PAYMENT_STATUS_REFUNDED,
    apply_stripe_autopilot_activation_webhook_event,
    verify_stripe_webhook_signature,
)
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_final_outreach_readiness import _prepare_final_ready_context


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def test_autopilot_request_creates_disabled_payment_gate_record(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "disabled")

    async def scenario(session_factory):
        client = _client()
        response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))

        assert response.status_code == 200, response.text
        payment_gate = response.json()["activation"]["payment_gate"]
        assert payment_gate["status"] == "not_started"
        assert payment_gate["required_for_live_outreach"] is True
        assert payment_gate["eligible_for_live_outreach"] is False
        assert payment_gate["checkout_available"] is False

        async with session_factory() as session:
            payments = (await session.execute(select(AutopilotActivationPayment))).scalars().all()
        assert len(payments) == 1
        assert payments[0].provider == "stripe"
        assert payments[0].status == "not_started"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_mock_checkout_creates_checkout_state_without_external_provider(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")

    async def scenario(session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text

        response = client.post("/api/vehicle-requests/1/autopilot-payment-gate/checkout", headers=_buyer_headers(1), json={})

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["checkout_available"] is True
        assert payload["external_provider_called"] is False
        assert payload["checkout_url"].startswith("https://checkout.stripe.test/autopilot/mock/")
        assert payload["payment_gate"]["status"] == PAYMENT_STATUS_CHECKOUT_CREATED
        assert payload["payment_gate"]["checkout_available"] is True

        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
        assert payment.status == PAYMENT_STATUS_CHECKOUT_CREATED
        assert payment.checkout_session_id.startswith("cs_mock_autopilot_")
        assert payment.provider_payload_summary_json["raw_sensitive_payload_stored"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_stripe_webhook_signature_and_payment_state_idempotency(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text

        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.payment_intent_id = "pi_autopilot_test"
            await session.commit()

        event = {
            "id": "evt_autopilot_authorized",
            "type": "payment_intent.amount_capturable_updated",
            "data": {
                "object": {
                    "object": "payment_intent",
                    "id": "pi_autopilot_test",
                    "status": "requires_capture",
                    "amount_capturable": 9900,
                    "currency": "usd",
                    "metadata": {"activation_payment_id": str(payment.id)},
                }
            },
        }
        body = json.dumps(event, separators=(",", ":")).encode("utf-8")
        timestamp = 1_800_000_000
        secret = "whsec_autopilot_test"
        signature = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("utf-8") + body, hashlib.sha256).hexdigest()
        assert verify_stripe_webhook_signature(body, f"t={timestamp},v1={signature}", secret, now=timestamp)
        assert not verify_stripe_webhook_signature(body, f"t={timestamp},v1=bad", secret, now=timestamp)

        async with session_factory() as session:
            first = await apply_stripe_autopilot_activation_webhook_event(session, event)
            second = await apply_stripe_autopilot_activation_webhook_event(session, event)
            await session.commit()
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()

        assert first["processed"] is True
        assert first["reason"] == "status_changed"
        assert second["reason"] == "duplicate_event"
        assert payment.status == PAYMENT_STATUS_AUTHORIZED
        assert len(payment.status_history_json) == 1
        assert payment.provider_payload_summary_json["raw_sensitive_payload_stored"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_execution_gate_blocks_unpaid_run_without_side_effects(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "disabled")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "false")

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert payload["payment_gate"]["status"] == "not_started"
        assert payload["external_provider_called"] is False
        assert payload["outbound_record_created"] is False
        assert any("Stripe activation payment" in reason for reason in payload["blocking_reasons"])
        assert any("kill switch" in reason.lower() for reason in payload["blocking_reasons"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


@pytest.mark.parametrize(
    "payment_status",
    [PAYMENT_STATUS_REFUNDED, PAYMENT_STATUS_CREDIT_ISSUED, PAYMENT_STATUS_EXPIRED, PAYMENT_STATUS_FAILED],
)
def test_live_execution_gate_blocks_terminal_payment_states_without_side_effects(monkeypatch, payment_status):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = payment_status
            payment.updated_at = utc_now()
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert payload["payment_gate"]["status"] == payment_status
        assert payload["external_provider_called"] is False
        assert payload["outbound_record_created"] is False
        assert any("Stripe activation payment" in reason for reason in payload["blocking_reasons"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_internal_canary_requires_approved_target_allowlist(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON", '["vehicle_request:999"]')
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_AUTHORIZED
            payment.authorized_at = utc_now()
            payment.refund_or_credit_window_ends_at = payment.authorized_at + timedelta(hours=72)
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["internal_canary_enabled"] is True
        assert payload["external_provider_called"] is False
        assert payload["outbound_record_created"] is False
        assert any("canary target" in reason.lower() for reason in payload["blocking_reasons"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_execution_gate_retries_are_idempotent_and_non_sending(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_AUTHORIZED
            payment.authorized_at = utc_now()
            payment.refund_or_credit_window_ends_at = payment.authorized_at + timedelta(hours=72)
            await session.commit()
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["idempotency_key"] == second_payload["idempotency_key"]
        assert first_payload["external_provider_called"] is False
        assert second_payload["external_provider_called"] is False
        assert first_payload["outbound_record_created"] is False
        assert second_payload["outbound_record_created"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_autopilot_quote_yield_summary_records_refund_eligibility_and_quote_yield(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_BETA_REFUND_WINDOW_HOURS", "72")

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        now = utc_now()
        async with session_factory() as session:
            target = (await session.execute(select(AutopilotDealerTarget))).scalars().first()
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_PAID
            payment.paid_at = now - timedelta(hours=80)
            payment.refund_or_credit_window_ends_at = now - timedelta(hours=8)
            target.outreach_sent_at = now - timedelta(hours=80)
            target.request_state_snapshot = "TX"
            target.make_snapshot = "Toyota"
            target.dealer_group_snapshot = "Austin Toyota Group"
            target.route_strategy_type_snapshot = "email"
            target.route_channel_snapshot = "email"
            target.outcome_status = "sent"
            await session.commit()

        eligible_response = client.get(
            "/api/admin/autopilot/quote-yield-summary?since_hours=720",
            headers=_admin_headers(),
        )
        assert eligible_response.status_code == 200, eligible_response.text
        eligible = eligible_response.json()
        assert eligible["dealer_targets_attempted"] >= 1
        assert eligible["refund_or_credit_eligible_count"] == 1
        assert eligible["refund_or_credit_eligible_payment_ids"]

        async with session_factory() as session:
            target = (await session.execute(select(AutopilotDealerTarget))).scalars().first()
            conversation = Conversation(
                buyer_id=1,
                dealer_id=target.dealer_id,
                vehicle_request_id=1,
                channel=ConversationChannel.EMAIL,
                state=ConversationState.ACTIVE,
                subject_line="Autopilot quote response",
                dealer_email="sales@austintoyota.example",
                disclosure_version="email-v1",
                policy_snapshot_id="policy-test",
                policy_snapshot_json={"allowed": True},
            )
            session.add(conversation)
            await session.flush()
            response_message = Message(
                conversation_id=conversation.id,
                autopilot_outreach_run_id=run_id,
                autopilot_dealer_target_id=target.id,
                buyer_id=1,
                provider="sendgrid",
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Re: Autopilot quote response",
                body_text="Here is an itemized quote.",
                body_html=None,
                from_address="sales@austintoyota.example",
                to_address="buyer1@example.com",
                raw_payload={"source": "test"},
                delivery_status="received",
                parse_status="parsed",
                received_at=now - timedelta(hours=70),
            )
            session.add(response_message)
            await session.flush()
            quote = Quote(
                conversation_id=conversation.id,
                autopilot_outreach_run_id=run_id,
                autopilot_dealer_target_id=target.id,
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=target.dealer_id,
                source_message_id=response_message.id,
                source_type="autopilot_response",
                vehicle_price=40500,
                dealer_discount=1000,
                manufacturer_incentives=0,
                clean_selling_price=40500,
                conditional_rebates_total=0,
                dealer_addons_total=0,
                doc_fee=225,
                tax=2600,
                registration=250,
                other_fees_total=0,
                out_the_door_total=43575,
                clean_out_the_door_total=43575,
                comparable_score=1.0,
                parse_confidence=0.95,
                needs_clarification=False,
                status=QuoteStatus.VERIFIED,
            )
            session.add(quote)
            await session.flush()
            target.first_response_message_id = response_message.id
            target.first_response_at = response_message.received_at
            target.first_quote_id = quote.id
            target.first_quote_at = quote.created_at
            target.outcome_status = "usable_quote_received"
            await session.commit()

        yielded_response = client.get(
            "/api/admin/autopilot/quote-yield-summary?since_hours=720",
            headers=_admin_headers(),
        )
        assert yielded_response.status_code == 200, yielded_response.text
        yielded = yielded_response.json()
        assert yielded["first_response_count"] >= 1
        assert yielded["usable_quote_count"] >= 1
        assert yielded["refund_or_credit_eligible_count"] == 0
        assert yielded["groups"]["channel"][0]["dimension"] == "channel"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
