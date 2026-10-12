import asyncio
import hashlib
import hmac
import json
import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from packages.core.enums import ConversationChannel, ConversationState, MessageDirection, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationPayment,
    AuditEvent,
    AutopilotOutreachRun,
    AutopilotDealerTarget,
    AutopilotDispatch,
    Buyer,
    Conversation,
    DealerContactPoint,
    BuyerNotificationDelivery,
    PilotEngagement,
    PilotRefund,
    Purchase,
    EmailDeliveryEvent,
    Message,
    Quote,
    VehicleRequest,
)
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
    autopilot_stripe_config,
    payment_gate_summary,
    update_autopilot_activation_payment_status,
    verify_stripe_webhook_signature,
)
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import accept_contract, cancel
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import (
    _channel_record_counts,
    _prepare_paid_outreach_plan,
)


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


async def _accept_checkout_contract(session_factory, monkeypatch):
    async def ready(_db):
        return []

    monkeypatch.setattr("services.pilot.lifecycle.launch_blockers", ready)
    async with session_factory() as session:
        session.add(DealerContactPoint(
            dealer_id=1,
            channel="email",
            contact_value="sales@austintoyota.example",
            is_active=True,
            last_verified_at=utc_now(),
            discovery_source="dealer_website",
            metadata_json={"source_url": "https://austintoyota.example/contact"},
        ))
        buyer = await session.get(Buyer, 1)
        vehicle = await session.get(VehicleRequest, 1)
        await accept_contract(
            session,
            buyer,
            vehicle,
            contract_sha256=digest(contract()),
            purchase_within_days=30,
        )
        await session.commit()


async def _add_verified_pilot_contact(session_factory):
    async with session_factory() as session:
        session.add(DealerContactPoint(
            dealer_id=1, channel="email", contact_value="sales@austintoyota.example",
            is_active=True, last_verified_at=utc_now(), discovery_source="dealer_website",
            metadata_json={"source_url": "https://austintoyota.example/contact"},
        ))
        await session.commit()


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


def test_autopilot_checkout_defaults_to_automatic_capture(monkeypatch):
    monkeypatch.delenv("OTDZEN_AUTOPILOT_STRIPE_CAPTURE_METHOD", raising=False)

    assert autopilot_stripe_config().capture_method == "automatic"


def test_mock_checkout_creates_checkout_state_without_external_provider(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")

    async def scenario(session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text
        await _accept_checkout_contract(session_factory, monkeypatch)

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


class _FakeStripeCheckoutResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def _valid_stripe_checkout_session_response():
    return {
        "object": "checkout.session",
        "id": "cs_test_autopilot_valid",
        "url": "https://checkout.stripe.com/c/pay/cs_test_autopilot_valid",
        "mode": "payment",
        "livemode": False,
        "status": "open",
        "payment_status": "unpaid",
        "amount_total": 9900,
        "currency": "usd",
        "payment_intent": {
            "id": "pi_autopilot_valid",
            "customer_email": "must-not-be-persisted@example.test",
        },
        "customer": {
            "id": "cus_autopilot_valid",
            "email": "must-not-be-persisted@example.test",
        },
    }


def _configure_test_provider_checkout(monkeypatch, payload):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_SECRET_KEY", "sk_test_autopilot_provider")
    monkeypatch.setenv(
        "OTDZEN_STRIPE_AUTOPILOT_PRICE_ID",
        "price_autopilot_test",
    )
    monkeypatch.setattr(
        "services.billing.autopilot_activation.request.urlopen",
        lambda _request, timeout=15: _FakeStripeCheckoutResponse(payload),
    )


def test_provider_checkout_validates_session_and_summarizes_references(monkeypatch):
    _configure_test_provider_checkout(
        monkeypatch,
        _valid_stripe_checkout_session_response(),
    )

    async def scenario(session_factory):
        client = _client()
        request_response = client.post(
            "/api/vehicle-requests/1/request-autopilot",
            headers=_buyer_headers(1),
        )
        assert request_response.status_code == 200, request_response.text
        await _accept_checkout_contract(session_factory, monkeypatch)

        response = client.post(
            "/api/vehicle-requests/1/autopilot-payment-gate/checkout",
            headers=_buyer_headers(1),
            json={},
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["checkout_available"] is True
        assert payload["external_provider_called"] is True
        assert (
            payload["checkout_url"]
            == "https://checkout.stripe.com/c/pay/cs_test_autopilot_valid"
        )

        async with session_factory() as session:
            payment = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalar_one()
        assert payment.status == PAYMENT_STATUS_CHECKOUT_CREATED
        assert payment.checkout_session_id == "cs_test_autopilot_valid"
        assert payment.payment_intent_id == "pi_autopilot_valid"
        assert payment.customer_id == "cus_autopilot_valid"
        assert (
            payment.provider_payload_summary_json["payment_intent"]
            == "pi_autopilot_valid"
        )
        assert (
            payment.provider_payload_summary_json["customer"]
            == "cus_autopilot_valid"
        )
        assert (
            "must-not-be-persisted"
            not in json.dumps(payment.provider_payload_summary_json)
        )

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


@pytest.mark.parametrize(
    ("override", "value"),
    [
        ("id", "not-a-checkout-session"),
        ("url", "http://checkout.stripe.com/c/pay/cs_test_insecure"),
        ("url", "https://checkout.stripe.example/c/pay/cs_test_wrong_host"),
        ("mode", "subscription"),
        ("livemode", True),
        ("amount_total", 100),
        ("currency", "cad"),
    ],
)
def test_provider_checkout_rejects_mismatched_session_without_persisting_url(
    monkeypatch,
    override,
    value,
):
    provider_payload = _valid_stripe_checkout_session_response()
    provider_payload[override] = value
    _configure_test_provider_checkout(monkeypatch, provider_payload)

    async def scenario(session_factory):
        client = _client()
        request_response = client.post(
            "/api/vehicle-requests/1/request-autopilot",
            headers=_buyer_headers(1),
        )
        assert request_response.status_code == 200, request_response.text
        await _accept_checkout_contract(session_factory, monkeypatch)

        response = client.post(
            "/api/vehicle-requests/1/autopilot-payment-gate/checkout",
            headers=_buyer_headers(1),
            json={},
        )

        assert response.status_code == 502, response.text
        assert response.json()["detail"] == (
            "Autopilot activation checkout could not be created"
        )

        async with session_factory() as session:
            payment = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalar_one()
        assert payment.status == "not_started"
        assert payment.checkout_session_id is None
        assert payment.checkout_url is None
        assert payment.payment_intent_id is None
        assert payment.customer_id is None

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_checkout_rejects_client_controlled_return_urls(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")

    async def scenario(_session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text

        response = client.post(
            "/api/vehicle-requests/1/autopilot-payment-gate/checkout",
            headers=_buyer_headers(1),
            json={
                "success_url": "https://attacker.example/payment-complete",
                "cancel_url": "https://attacker.example/payment-cancelled",
            },
        )

        assert response.status_code == 422, response.text

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_authorized_payment_is_not_live_eligible(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text

        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_AUTHORIZED
            payment.authorized_at = utc_now()
            summary = payment_gate_summary(payment)

        assert summary["eligible_for_live_outreach"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_stripe_webhook_signature_and_payment_state_idempotency(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")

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
            "livemode": False,
            "data": {
                "object": {
                    "object": "payment_intent",
                    "id": "pi_autopilot_test",
                    "status": "requires_capture",
                    "amount": 9900,
                    "amount_capturable": 9900,
                    "currency": "usd",
                    "metadata": {
                        "activation_payment_id": str(payment.id),
                        "activation_request_id": str(payment.activation_request_id),
                        "vehicle_request_id": str(payment.vehicle_request_id),
                        "buyer_id": str(payment.buyer_id),
                        "beta_policy_version": payment.beta_policy_version,
                    },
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


def test_signed_stripe_events_require_exact_scope_amount_currency_and_livemode(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", "whsec_autopilot_test")

    def signed_headers(body: bytes) -> dict[str, str]:
        timestamp = int(time.time())
        signature = hmac.new(
            b"whsec_autopilot_test",
            f"{timestamp}.".encode("utf-8") + body,
            hashlib.sha256,
        ).hexdigest()
        return {
            "content-type": "application/json",
            "Stripe-Signature": f"t={timestamp},v1={signature}",
        }

    async def scenario(session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text

        await _accept_checkout_contract(session_factory, monkeypatch)

        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.payment_intent_id = "pi_autopilot_strict"
            await session.commit()
            payment_id = payment.id
            activation_request_id = payment.activation_request_id
            vehicle_request_id = payment.vehicle_request_id
            buyer_id = payment.buyer_id
            beta_policy_version = payment.beta_policy_version

        base_object = {
            "object": "payment_intent",
            "id": "pi_autopilot_strict",
            "status": "succeeded",
            "amount": 9900,
            "amount_received": 9900,
            "currency": "usd",
            "metadata": {
                "activation_payment_id": str(payment_id),
                "activation_request_id": str(activation_request_id),
                "vehicle_request_id": str(vehicle_request_id),
                "buyer_id": str(buyer_id),
                "beta_policy_version": beta_policy_version,
            },
        }

        cases = [
            ("evt_wrong_amount", {"amount": 100}, False, "amount_mismatch"),
            ("evt_wrong_currency", {"currency": "cad"}, False, "currency_mismatch"),
            (
                "evt_wrong_scope",
                {
                    "metadata": {
                        **base_object["metadata"],
                        "buyer_id": str(buyer_id + 1),
                    }
                },
                False,
                "scope_mismatch",
            ),
            ("evt_wrong_livemode", {}, True, "livemode_mismatch"),
        ]
        for event_id, object_overrides, livemode, expected_reason in cases:
            event = {
                "id": event_id,
                "type": "payment_intent.succeeded",
                "livemode": livemode,
                "data": {"object": {**base_object, **object_overrides}},
            }
            body = json.dumps(event, separators=(",", ":")).encode("utf-8")
            response = client.post(
                "/api/webhooks/stripe/autopilot-activation",
                content=body,
                headers=signed_headers(body),
            )
            assert response.status_code == 200, response.text
            assert response.json()["processed"] is False
            assert response.json()["reason"] == expected_reason

        valid_event = {
            "id": "evt_strict_valid",
            "type": "payment_intent.succeeded",
            "livemode": False,
            "data": {"object": base_object},
        }
        valid_body = json.dumps(valid_event, separators=(",", ":")).encode("utf-8")
        valid_response = client.post(
            "/api/webhooks/stripe/autopilot-activation",
            content=valid_body,
            headers=signed_headers(valid_body),
        )
        assert valid_response.status_code == 200, valid_response.text
        assert valid_response.json()["processed"] is True
        assert valid_response.json()["payment_gate"]["status"] == PAYMENT_STATUS_PAID
        assert valid_response.json()["payment_gate"]["eligible_for_live_outreach"] is True

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


@pytest.mark.parametrize("stale_contract", [False, True])
def test_paid_webhook_without_accepted_contract_requires_refund_review(monkeypatch, stale_contract):
    secret = "whsec_unaccepted_pilot"
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", secret)

    async def scenario(session_factory):
        client = _client()
        requested = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert requested.status_code == 200, requested.text
        if stale_contract:
            await _accept_checkout_contract(session_factory, monkeypatch)
        async with session_factory() as session:
            if stale_contract:
                engagement = (await session.execute(select(PilotEngagement))).scalar_one()
                engagement.contract_version = "outdated-pilot-version"
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.checkout_session_id = "cs_test_unaccepted"
            payment.payment_intent_id = "pi_test_unaccepted"
            payment.status = "checkout_created"
            payment.mode = "test"
            await session.commit()
            event = {"id": "evt_unaccepted_paid", "type": "checkout.session.completed", "livemode": False,
                "data": {"object": {"object": "checkout.session", "id": payment.checkout_session_id,
                    "mode": "payment", "payment_status": "paid", "payment_intent": payment.payment_intent_id,
                    "amount_total": payment.amount_cents, "currency": payment.currency,
                    "metadata": {"activation_payment_id": str(payment.id),
                        "activation_request_id": str(payment.activation_request_id),
                        "vehicle_request_id": str(payment.vehicle_request_id), "buyer_id": str(payment.buyer_id),
                        "beta_policy_version": payment.beta_policy_version}}}}
        body = json.dumps(event, separators=(",", ":")).encode()
        timestamp = int(time.time())
        signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
        response = client.post("/api/webhooks/stripe/autopilot-activation", content=body,
            headers={"Stripe-Signature": f"t={timestamp},v1={signature}", "content-type": "application/json"})
        assert response.status_code == 200, response.text
        expected = "pilot_contract_version_stale" if stale_contract else "pilot_contract_acceptance_required"
        assert response.json()["reason"] == f"{expected}_refund_review"
        assert response.json()["payment_gate"]["eligible_for_live_outreach"] is False
        assert response.json()["payment_gate"]["label"] == "Paid — refund review required"
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            audits = (await session.execute(select(AuditEvent))).scalars().all()
            notifications = (await session.execute(select(BuyerNotificationDelivery))).scalars().all()
            runs = (await session.execute(select(AutopilotOutreachRun))).scalars().all()
            grants = (await session.execute(select(Purchase).where(Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        assert payment.refund_credit_eligibility_status == "operator_refund_review_required"
        assert any(event.event_type == "autopilot.activation_payment_refund_review_required" for event in audits)
        assert not notifications
        assert not runs
        assert not grants

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_cancelled_late_charge_queues_refund_without_payment_receipt(monkeypatch):
    secret = "whsec_cancelled_late_receipt"
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")
    monkeypatch.setenv("OTDZEN_STRIPE_WEBHOOK_SECRET", secret)
    monkeypatch.setattr("services.billing.autopilot_activation._expire_stripe_checkout_session",
        lambda *_args: "open")

    async def scenario(session_factory):
        client = _client()
        requested = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert requested.status_code == 200
        await _accept_checkout_contract(session_factory, monkeypatch)
        async with session_factory() as session:
            row = (await session.execute(select(PilotEngagement))).scalar_one()
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = "checkout_created"
            payment.mode = "test"
            payment.checkout_session_id = "cs_test_cancelled_late_receipt"
            payment.payment_intent_id = "pi_test_cancelled_late_receipt"
            payment.checkout_url = "https://checkout.stripe.com/test"
            row.payment_id = payment.id
            row.active_slot = 1
            await cancel(session, row)
            assert payment.metadata_json.get("checkout_expiration_requires_review")
            await session.commit()
            event = {"id": "evt_cancelled_late_receipt", "type": "checkout.session.completed",
                "livemode": False, "data": {"object": {"object": "checkout.session",
                    "id": payment.checkout_session_id, "mode": "payment", "payment_status": "paid",
                    "payment_intent": payment.payment_intent_id, "amount_total": payment.amount_cents,
                    "currency": payment.currency, "metadata": {
                        "activation_payment_id": str(payment.id),
                        "activation_request_id": str(payment.activation_request_id),
                        "vehicle_request_id": str(payment.vehicle_request_id),
                        "buyer_id": str(payment.buyer_id),
                        "beta_policy_version": payment.beta_policy_version}}}}
        body = json.dumps(event, separators=(",", ":")).encode()
        timestamp = int(time.time())
        signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
        response = client.post("/api/webhooks/stripe/autopilot-activation", content=body,
            headers={"Stripe-Signature": f"t={timestamp},v1={signature}",
                "content-type": "application/json"})
        assert response.status_code == 200, response.text
        assert response.json()["reason"] == "cancelled_before_outreach_refund_queued"
        assert response.json()["payment_gate"]["eligible_for_live_outreach"] is False
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            refunds = (await session.execute(select(PilotRefund))).scalars().all()
            receipts = (await session.execute(select(BuyerNotificationDelivery).where(
                BuyerNotificationDelivery.notification_type == "payment_receipt"))).scalars().all()
            grants = (await session.execute(select(Purchase).where(
                Purchase.provider == "autopilot_entitlement_grant"))).scalars().all()
        assert payment.status == "paid" and payment.refund_credit_eligibility_status == "refund_queued"
        assert len(refunds) == 1 and not receipts and not grants

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_payment_state_transitions_cannot_regress_or_regrant_revoked_access(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")

    async def scenario(session_factory):
        client = _client()
        request_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert request_response.status_code == 200, request_response.text

        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_PAID
            update_autopilot_activation_payment_status(
                payment,
                status=PAYMENT_STATUS_EXPIRED,
                reason="late_checkout_expired",
                provider_event_id="evt_late_expired",
            )
            assert payment.status == PAYMENT_STATUS_PAID

            payment.payment_intent_id = "pi_autopilot_refunded"
            refund_result = await apply_stripe_autopilot_activation_webhook_event(
                session,
                {
                    "id": "evt_refunded",
                    "type": "charge.refunded",
                    "livemode": False,
                    "data": {
                        "object": {
                            "object": "charge",
                            "id": "ch_autopilot_refunded",
                            "amount": 9900,
                            "amount_refunded": 9900,
                            "currency": "usd",
                            "payment_intent": "pi_autopilot_refunded",
                        }
                    },
                },
            )
            assert refund_result["processed"] is True
            assert payment.status == PAYMENT_STATUS_REFUNDED

            late_succeeded_result = await apply_stripe_autopilot_activation_webhook_event(
                session,
                {
                    "id": "evt_late_succeeded",
                    "type": "payment_intent.succeeded",
                    "livemode": False,
                    "data": {
                        "object": {
                            "object": "payment_intent",
                            "id": "pi_autopilot_refunded",
                            "status": "succeeded",
                            "amount": 9900,
                            "amount_received": 9900,
                            "currency": "usd",
                            "metadata": {
                                "activation_payment_id": str(payment.id),
                                "activation_request_id": str(payment.activation_request_id),
                                "vehicle_request_id": str(payment.vehicle_request_id),
                                "buyer_id": str(payment.buyer_id),
                                "beta_policy_version": payment.beta_policy_version,
                            },
                        }
                    },
                },
            )
            assert late_succeeded_result["processed"] is True
            assert payment.status == PAYMENT_STATUS_REFUNDED

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_execution_gate_blocks_unpaid_run_without_side_effects(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "disabled")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "false")

    async def scenario(session_factory):
        client = _client()
        await _add_verified_pilot_contact(session_factory)
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            payment = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalar_one()
            payment.status = "not_started"
            payment.paid_at = None
            payment.refund_or_credit_window_ends_at = None
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "activation_payment_not_paid"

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
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")

    async def scenario(session_factory):
        client = _client()
        await _add_verified_pilot_contact(session_factory)
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = payment_status
            payment.updated_at = utc_now()
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "activation_payment_not_paid"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_authorized_but_uncaptured_payment_cannot_dispatch(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")

    async def scenario(session_factory):
        client = _client()
        await _add_verified_pilot_contact(session_factory)
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_AUTHORIZED
            payment.authorized_at = utc_now()
            payment.refund_or_credit_window_ends_at = payment.authorized_at + timedelta(hours=72)
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "activation_payment_not_paid"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_execution_retries_send_once_and_replay_without_new_side_effects(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")

    async def scenario(session_factory):
        client = _client()
        await _add_verified_pilot_contact(session_factory)
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_PAID
            payment.paid_at = utc_now()
            payment.refund_or_credit_window_ends_at = payment.paid_at + timedelta(hours=72)
            await session.commit()
            before_counts = {
                "dispatches": int(
                    (
                        await session.execute(
                            select(func.count(AutopilotDispatch.id))
                        )
                    ).scalar_one()
                ),
                "messages": int(
                    (
                        await session.execute(select(func.count(Message.id)))
                    ).scalar_one()
                ),
                "deliveries": int(
                    (
                        await session.execute(
                            select(func.count(EmailDeliveryEvent.id))
                        )
                    ).scalar_one()
                ),
            }

        first = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["status"] == "sent"
        assert second_payload["status"] == "sent"
        assert first_payload["new_dispatch_count"] == 1
        assert second_payload["new_dispatch_count"] == 0
        assert second_payload["replayed_count"] == 1
        assert first_payload["external_provider_called"] is False
        assert second_payload["external_provider_called"] is False

        async with session_factory() as session:
            after_counts = {
                "dispatches": int(
                    (
                        await session.execute(
                            select(func.count(AutopilotDispatch.id))
                        )
                    ).scalar_one()
                ),
                "messages": int(
                    (
                        await session.execute(select(func.count(Message.id)))
                    ).scalar_one()
                ),
                "deliveries": int(
                    (
                        await session.execute(
                            select(func.count(EmailDeliveryEvent.id))
                        )
                    ).scalar_one()
                ),
            }
        assert after_counts == {
            "dispatches": before_counts["dispatches"] + 1,
            "messages": before_counts["messages"] + 1,
            "deliveries": before_counts["deliveries"] + 1,
        }

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_autopilot_quote_yield_summary_records_refund_eligibility_and_quote_yield(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_BETA_REFUND_WINDOW_HOURS", "72")

    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)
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
                autopilot_outreach_run_id=plan.run_id,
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
                autopilot_outreach_run_id=plan.run_id,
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
