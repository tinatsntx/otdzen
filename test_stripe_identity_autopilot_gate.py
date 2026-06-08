import asyncio
import hashlib
import hmac
import json
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from packages.core.time import utc_now
from packages.db.models import (
    AuditEvent,
    AutopilotActivationPayment,
    AutopilotOutreachRun,
    BuyerCommunicationConsent,
    BuyerIdentityVerification,
    SmsMessage,
)
from services.api.security import reset_rate_limit_store
from services.billing.autopilot_activation import PAYMENT_STATUS_AUTHORIZED
from services.identity import stripe_identity as stripe_identity_service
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


def _enable_identity_mock(monkeypatch) -> None:
    monkeypatch.setenv("OTDZEN_APP_URL", "https://otdzen.app")
    monkeypatch.setenv("OTDZEN_STRIPE_IDENTITY_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_STRIPE_IDENTITY_MODE", "mock")
    monkeypatch.setenv("STRIPE_IDENTITY_VERIFICATION_FLOW_ID", "vf_test_autopilot")
    monkeypatch.setenv("STRIPE_IDENTITY_VERIFICATION_LINK", "https://verify.stripe.test/static")


def _stripe_signature(body: bytes, secret: str) -> str:
    timestamp = int(time.time())
    digest = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("utf-8") + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def test_identity_verification_session_is_buyer_scoped_and_idempotent(monkeypatch):
    _enable_identity_mock(monkeypatch)

    async def scenario(session_factory):
        client = _client()

        unauthorized = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(2),
            json={"vehicle_request_id": 1},
        )
        assert unauthorized.status_code == 404

        before_activation = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1},
        )
        assert before_activation.status_code == 400
        assert "Autopilot activation" in before_activation.json()["detail"]

        activation = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation.status_code == 200, activation.text

        first = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={
                "vehicle_request_id": 1,
                "return_url": "https://malicious.example/identity/complete",
            },
        )
        second = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1},
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["verification_available"] is True
        assert first_payload["external_provider_called"] is False
        assert first_payload["verification_url"].startswith("https://verify.stripe.test/autopilot/mock/")
        assert second_payload["identity_gate"]["buyer_identity_verification_id"] == first_payload["identity_gate"]["buyer_identity_verification_id"]
        assert second_payload["identity_gate"]["stripe_verification_session_id"] == first_payload["identity_gate"]["stripe_verification_session_id"]
        assert first_payload["identity_gate"]["identity_status"] == "requires_input"
        assert first_payload["identity_gate"]["stripe_identity_enabled"] is True
        assert first_payload["identity_gate"]["session_available"] is True
        assert first_payload["identity_gate"]["autopilot_activation_allowed"] is False

        async with session_factory() as session:
            records = (await session.execute(select(BuyerIdentityVerification))).scalars().all()

        assert len(records) == 1
        assert records[0].buyer_id == 1
        assert records[0].vehicle_request_id == 1
        assert records[0].status == "requires_input"
        assert records[0].provider_payload_summary_json["raw_sensitive_payload_stored"] is False
        assert "malicious.example" not in str(records[0].provider_payload_summary_json)

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_identity_webhook_verifies_signature_updates_gate_and_stores_safe_summary(monkeypatch):
    _enable_identity_mock(monkeypatch)
    webhook_secret = "whsec_identity_test"
    monkeypatch.setenv("STRIPE_IDENTITY_WEBHOOK_SECRET", webhook_secret)

    async def scenario(session_factory):
        client = _client()
        activation = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation.status_code == 200, activation.text

        created = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1},
        )
        assert created.status_code == 200, created.text
        identity_id = created.json()["identity_gate"]["buyer_identity_verification_id"]
        session_id = created.json()["identity_gate"]["stripe_verification_session_id"]

        event = {
            "id": "evt_identity_verified_autopilot",
            "type": "identity.verification_session.verified",
            "data": {
                "object": {
                    "object": "identity.verification_session",
                    "id": session_id,
                    "status": "verified",
                    "type": "verification_flow",
                    "verification_flow": "vf_test_autopilot",
                    "metadata": {
                        "buyer_identity_verification_id": str(identity_id),
                        "buyer_id": "1",
                        "vehicle_request_id": "1",
                    },
                    "provided_details": {"email": "buyer1@example.com", "phone": "+15551234567"},
                    "verified_outputs": {"email": "buyer1@example.com", "phone": "+15551234567"},
                    "url": "https://verify.stripe.test/private-url",
                    "client_secret": "ivs_secret_should_not_be_stored",
                }
            },
        }
        body = json.dumps(event, separators=(",", ":")).encode("utf-8")
        bad_signature = client.post(
            "/api/webhooks/stripe/identity",
            content=body,
            headers={"Stripe-Signature": "t=1,v1=bad", "content-type": "application/json"},
        )
        assert bad_signature.status_code == 400

        first = client.post(
            "/api/webhooks/stripe/identity",
            content=body,
            headers={"Stripe-Signature": _stripe_signature(body, webhook_secret), "content-type": "application/json"},
        )
        duplicate = client.post(
            "/api/webhooks/stripe/identity",
            content=body,
            headers={"Stripe-Signature": _stripe_signature(body, webhook_secret), "content-type": "application/json"},
        )

        assert first.status_code == 200, first.text
        assert duplicate.status_code == 200, duplicate.text
        first_payload = first.json()
        assert first_payload["processed"] is True
        assert first_payload["identity_gate"]["identity_status"] == "verified"
        assert first_payload["identity_gate"]["email_verified"] is True
        assert first_payload["identity_gate"]["phone_verified"] is True
        assert first_payload["identity_gate"]["sms_consent_status"] == "not_set"
        assert first_payload["identity_gate"]["autopilot_activation_allowed"] is False
        assert duplicate.json()["reason"] == "duplicate_event"

        consent = client.post(
            "/api/buyer/sms-consent",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1, "status": "declined", "source_path": "/autopilot/sms-preferences"},
        )
        assert consent.status_code == 200, consent.text
        assert consent.json()["identity_gate"]["autopilot_activation_allowed"] is True

        status = client.get("/api/identity/status?vehicle_request_id=1", headers=_buyer_headers(1))
        assert status.status_code == 200
        assert status.json()["identity_gate"]["autopilot_activation_allowed"] is True

        async with session_factory() as session:
            record = await session.get(BuyerIdentityVerification, identity_id)

        assert record.status == "verified"
        assert record.email_verified is True
        assert record.phone_verified is True
        assert len(record.status_history_json) == 2
        assert record.provider_payload_summary_json["raw_sensitive_payload_stored"] is False
        assert record.provider_payload_summary_json["url_returned_to_buyer"] is True
        stored_summary = json.dumps(record.provider_payload_summary_json, sort_keys=True)
        assert "verified_outputs" not in stored_summary
        assert "buyer1@example.com" not in stored_summary
        assert "+15551234567" not in stored_summary
        assert "ivs_secret_should_not_be_stored" not in stored_summary

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_identity_webhook_requires_verified_email_and_phone_outputs(monkeypatch):
    _enable_identity_mock(monkeypatch)
    webhook_secret = "whsec_identity_test"
    monkeypatch.setenv("STRIPE_IDENTITY_WEBHOOK_SECRET", webhook_secret)

    async def scenario(session_factory):
        client = _client()
        activation = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation.status_code == 200, activation.text

        created = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1},
        )
        assert created.status_code == 200, created.text
        identity_id = created.json()["identity_gate"]["buyer_identity_verification_id"]
        session_id = created.json()["identity_gate"]["stripe_verification_session_id"]

        event = {
            "id": "evt_identity_verified_missing_outputs",
            "type": "identity.verification_session.verified",
            "data": {
                "object": {
                    "object": "identity.verification_session",
                    "id": session_id,
                    "status": "verified",
                    "type": "document",
                    "verification_flow": "vf_test_autopilot",
                    "metadata": {
                        "buyer_identity_verification_id": str(identity_id),
                        "buyer_id": "1",
                        "vehicle_request_id": "1",
                    },
                    "provided_details": {"email": "buyer1@example.com", "phone": "+15551234567"},
                    "url": None,
                    "client_secret": "ivs_secret_should_not_be_stored",
                }
            },
        }
        body = json.dumps(event, separators=(",", ":")).encode("utf-8")

        response = client.post(
            "/api/webhooks/stripe/identity",
            content=body,
            headers={"Stripe-Signature": _stripe_signature(body, webhook_secret), "content-type": "application/json"},
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["identity_gate"]["identity_status"] == "verified"
        assert payload["identity_gate"]["email_verified"] is False
        assert payload["identity_gate"]["phone_verified"] is False
        assert payload["identity_gate"]["autopilot_activation_allowed"] is False
        assert any("email verification" in reason for reason in payload["identity_gate"]["blocked_reasons"])
        assert any("phone verification" in reason for reason in payload["identity_gate"]["blocked_reasons"])

        async with session_factory() as session:
            record = await session.get(BuyerIdentityVerification, identity_id)

        assert record.status == "verified"
        assert record.email_verified is False
        assert record.phone_verified is False
        assert record.verified_email_hash is None
        assert record.verified_phone_hash is None
        stored_summary = json.dumps(record.provider_payload_summary_json, sort_keys=True)
        assert "buyer1@example.com" not in stored_summary
        assert "+15551234567" not in stored_summary
        assert "ivs_secret_should_not_be_stored" not in stored_summary

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_identity_status_refreshes_late_stripe_verification_session(monkeypatch):
    _enable_identity_mock(monkeypatch)

    async def scenario(session_factory):
        client = _client()
        activation = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation.status_code == 200, activation.text

        created = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1},
        )
        assert created.status_code == 200, created.text
        identity_id = created.json()["identity_gate"]["buyer_identity_verification_id"]
        session_id = created.json()["identity_gate"]["stripe_verification_session_id"]

        monkeypatch.setenv("OTDZEN_STRIPE_IDENTITY_MODE", "test")
        monkeypatch.setenv("OTDZEN_STRIPE_SECRET_KEY", "sk_test_identity_refresh")

        def fake_retrieve_session(*, config, session_id: str):
            assert config.runtime_configured is True
            return {
                "object": "identity.verification_session",
                "id": session_id,
                "status": "verified",
                "type": "document",
                "verification_flow": "vf_test_autopilot",
                "metadata": {
                    "buyer_identity_verification_id": str(identity_id),
                    "buyer_id": "1",
                    "vehicle_request_id": "1",
                },
                "verified_outputs": {"email": "buyer1@example.com", "phone": "+15551234567"},
                "url": None,
                "client_secret": "ivs_secret_should_not_be_stored",
            }

        monkeypatch.setattr(stripe_identity_service, "_retrieve_stripe_identity_session", fake_retrieve_session)

        refreshed = client.get("/api/identity/status?vehicle_request_id=1", headers=_buyer_headers(1))
        assert refreshed.status_code == 200, refreshed.text
        payload = refreshed.json()
        assert payload["identity_gate"]["identity_status"] == "verified"
        assert payload["identity_gate"]["email_verified"] is True
        assert payload["identity_gate"]["phone_verified"] is True

        async with session_factory() as session:
            record = await session.get(BuyerIdentityVerification, identity_id)

        assert record.status == "verified"
        assert record.email_verified is True
        assert record.phone_verified is True
        assert record.verified_email_hash is not None
        assert record.verified_phone_hash is not None
        stored_summary = json.dumps(record.provider_payload_summary_json, sort_keys=True)
        assert "buyer1@example.com" not in stored_summary
        assert "+15551234567" not in stored_summary
        assert "ivs_secret_should_not_be_stored" not in stored_summary

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_identity_status_without_request_id_resolves_latest_buyer_context(monkeypatch):
    _enable_identity_mock(monkeypatch)

    async def scenario(session_factory):
        client = _client()
        activation = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation.status_code == 200, activation.text

        created = client.post(
            "/api/identity/verification-session",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1},
        )
        assert created.status_code == 200, created.text

        resolved = client.get("/api/identity/status", headers=_buyer_headers(1))
        assert resolved.status_code == 200, resolved.text
        payload = resolved.json()
        assert payload["vehicle_request_id"] == 1
        assert payload["identity_gate"]["buyer_identity_verification_id"] == created.json()["identity_gate"]["buyer_identity_verification_id"]
        assert payload["identity_gate"]["identity_status"] == "requires_input"

        missing = client.get("/api/identity/status", headers=_buyer_headers(2))
        assert missing.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_execution_gate_blocks_until_identity_and_sms_preference_are_decided(monkeypatch):
    _enable_identity_mock(monkeypatch)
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

        blocked = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert blocked.status_code == 200, blocked.text
        blocked_payload = blocked.json()
        assert blocked_payload["status"] == "blocked"
        assert blocked_payload["identity_gate"]["identity_status"] == "not_started"
        assert blocked_payload["identity_gate"]["autopilot_activation_allowed"] is False
        assert any("Stripe Identity verification" in reason for reason in blocked_payload["blocking_reasons"])
        assert any("SMS preference" in reason for reason in blocked_payload["blocking_reasons"])

        async with session_factory() as session:
            identity = BuyerIdentityVerification(
                buyer_id=1,
                vehicle_request_id=1,
                provider="stripe_identity",
                status="verified",
                stripe_verification_session_id="vs_verified_for_gate",
                stripe_verification_flow_id="vf_test_autopilot",
                email_verified=True,
                phone_verified=True,
                verified_email_hash="email-hash",
                verified_phone_hash="phone-hash",
                provider_payload_summary_json={"raw_sensitive_payload_stored": False},
                metadata_json={"raw_sensitive_payload_stored": False},
                verified_at=utc_now(),
            )
            consent = BuyerCommunicationConsent(
                buyer_id=1,
                vehicle_request_id=1,
                channel="sms",
                purpose="autopilot_status",
                status="declined",
                consent_text_version="test",
                source="test",
                declined_at=utc_now(),
            )
            session.add_all([identity, consent])
            await session.commit()

        resolved = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert resolved.status_code == 200, resolved.text
        resolved_payload = resolved.json()
        assert resolved_payload["identity_gate"]["identity_status"] == "verified"
        assert resolved_payload["identity_gate"]["email_verified"] is True
        assert resolved_payload["identity_gate"]["phone_verified"] is True
        assert resolved_payload["identity_gate"]["sms_consent_status"] == "declined"
        assert resolved_payload["identity_gate"]["autopilot_activation_allowed"] is True
        assert not any("Stripe Identity" in reason for reason in resolved_payload["blocking_reasons"])
        assert not any("SMS preference" in reason for reason in resolved_payload["blocking_reasons"])
        assert resolved_payload["external_provider_called"] is False
        assert resolved_payload["outbound_record_created"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_sms_channel_requires_sms_opt_in(monkeypatch):
    _enable_identity_mock(monkeypatch)
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_CHANNELS", "sms")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_SMS_LIVE", "true")

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            payment = (await session.execute(select(AutopilotActivationPayment))).scalar_one()
            payment.status = PAYMENT_STATUS_AUTHORIZED
            payment.authorized_at = utc_now()
            payment.refund_or_credit_window_ends_at = payment.authorized_at + timedelta(hours=72)
            run = await session.get(AutopilotOutreachRun, run_id)
            run.recommended_first_channel = "sms"
            identity = BuyerIdentityVerification(
                buyer_id=1,
                vehicle_request_id=1,
                provider="stripe_identity",
                status="verified",
                stripe_verification_session_id="vs_verified_sms_gate",
                stripe_verification_flow_id="vf_test_autopilot",
                email_verified=True,
                phone_verified=True,
                verified_email_hash="email-hash",
                verified_phone_hash="phone-hash",
                provider_payload_summary_json={"raw_sensitive_payload_stored": False},
                metadata_json={"raw_sensitive_payload_stored": False},
                verified_at=utc_now(),
            )
            consent = BuyerCommunicationConsent(
                buyer_id=1,
                vehicle_request_id=1,
                channel="sms",
                purpose="autopilot_status",
                status="declined",
                consent_text_version="test",
                source="test",
                declined_at=utc_now(),
            )
            session.add_all([identity, consent])
            await session.commit()

        declined = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert declined.status_code == 200, declined.text
        declined_payload = declined.json()
        assert declined_payload["identity_gate"]["sms_consent_status"] == "declined"
        assert declined_payload["identity_gate"]["autopilot_activation_allowed"] is True
        assert any("opt in to SMS" in reason for reason in declined_payload["blocking_reasons"])

        async with session_factory() as session:
            consent = (await session.execute(select(BuyerCommunicationConsent))).scalar_one()
            consent.status = "opted_in"
            consent.consented_at = utc_now()
            consent.declined_at = None
            await session.commit()

        opted_in = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert opted_in.status_code == 200, opted_in.text
        assert not any("opt in to SMS" in reason for reason in opted_in.json()["blocking_reasons"])

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_sms_webhook_records_redacted_message_and_ignores_purchase_approval(monkeypatch):
    monkeypatch.setenv("OTDZEN_STRIPE_IDENTITY_GATE_ENABLED", "false")
    monkeypatch.setenv("OTDZEN_STRIPE_IDENTITY_MODE", "disabled")
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "false")

    async def scenario(session_factory):
        client = _client()
        missing_phone = client.post(
            "/api/buyer/sms-consent",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1, "status": "opted_in"},
        )
        assert missing_phone.status_code == 400

        consent = client.post(
            "/api/buyer/sms-consent",
            headers=_buyer_headers(1),
            json={"vehicle_request_id": 1, "status": "opted_in", "phone": "+15551234567"},
        )
        assert consent.status_code == 200, consent.text

        inbound = client.post(
            "/api/webhooks/sms",
            data={
                "MessageSid": "SM_identity_gate_approval_text",
                "From": "+15551234567",
                "To": "+15557654321",
                "Body": "I approve the deposit and credit step.",
                "NumMedia": "0",
            },
        )
        assert inbound.status_code == 200, inbound.text
        assert "<Response" in inbound.text

        async with session_factory() as session:
            sms_message = (await session.execute(select(SmsMessage))).scalar_one()
            audit_event = (
                await session.execute(
                    select(AuditEvent).where(AuditEvent.event_type == "buyer.sms_message_received")
                )
            ).scalar_one()

        assert sms_message.buyer_id == 1
        assert sms_message.vehicle_request_id == 1
        assert sms_message.body_redacted == "[buyer sms received]"
        assert "approve" not in sms_message.body_redacted
        assert sms_message.raw_payload_summary_json["raw_body_stored"] is False
        assert sms_message.metadata_json["raw_body_stored"] is False
        assert audit_event.payload_json["sensitive_action_ignored"] is True
        assert audit_event.payload_json["approval_or_purchase_action_taken"] is False
        assert "I approve" not in json.dumps(audit_event.payload_json)

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
