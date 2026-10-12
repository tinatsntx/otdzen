from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import time
from typing import NamedTuple
from unittest.mock import patch

from sqlalchemy import select
from packages.core.time import utc_now
from services.pilot.contract import contract, digest

from packages.core.enums import GateStatus, GateType
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    BuyerNotificationDelivery,
    ContactDiscoveryAttempt,
    Conversation,
    DealerContactPoint,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    ProductEvent,
    SmsBridgeState,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from test_autopilot_activation_queue import (
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)


class PaidOutreachPlanFixture(NamedTuple):
    activation_id: int
    run_id: int
    target_set_id: int
    envelope_set_id: int
    approval_gate_id: int


async def _seed_verified_pilot_context(session) -> None:
    """The pilot send checks require a current dealer-owned email contact."""
    await _seed_ready_context(session)
    session.add(DealerContactPoint(
        dealer_id=1, channel="email", contact_value="sales@austintoyota.example",
        is_active=True, last_verified_at=utc_now(), discovery_source="dealer_website",
        metadata_json={"source_url": "https://austintoyota.example/contact"},
    ))
    await session.flush()


async def _channel_record_counts(session) -> dict[str, int]:
    models = {
        "conversations": Conversation,
        "messages": Message,
        "webforms": WebformAttempt,
        "sms_bridge_states": SmsBridgeState,
        "masked_number_bindings": MaskedNumberBinding,
        "voice_calls": VoiceCallAttempt,
        "contact_discovery": ContactDiscoveryAttempt,
        "webchat_transcripts": WebchatTranscript,
        "email_delivery_events": EmailDeliveryEvent,
    }
    return {
        name: len((await session.execute(select(model))).scalars().all())
        for name, model in models.items()
    }


def _signed_webhook_headers(body: bytes, secret: str) -> dict[str, str]:
    timestamp = int(time.time())
    signature = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + body,
        hashlib.sha256,
    ).hexdigest()
    return {
        "content-type": "application/json",
        "Stripe-Signature": f"t={timestamp},v1={signature}",
    }


def _prepare_paid_outreach_plan(
    client,
    *,
    buyer_id: int = 1,
    request_id: int = 1,
    approve: bool,
) -> PaidOutreachPlanFixture:
    secret = f"whsec_legacy_plan_{buyer_id}_{request_id}"
    env = {
        "OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED": "true",
        "OTDZEN_AUTOPILOT_STRIPE_MODE": "mock",
        "OTDZEN_STRIPE_WEBHOOK_SECRET": secret,
        "OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED": "false",
        "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH": "false",
        "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED": "false",
    }
    async def pilot_eligible(_db, _buyer, _request, **_kwargs):
        return {"eligible": True, "reasons": []}

    async def pilot_launch_ready(_db):
        return []

    with patch.dict(os.environ, env, clear=False), \
            patch("services.pilot.lifecycle.eligibility", new=pilot_eligible), \
            patch("services.pilot.lifecycle.launch_blockers", new=pilot_launch_ready):
        activation_response = client.post(
            f"/api/vehicle-requests/{request_id}/request-autopilot",
            headers=_buyer_headers(buyer_id),
        )
        assert activation_response.status_code == 200, activation_response.text
        activation_id = int(activation_response.json()["activation"]["id"])

        accepted = client.post(f"/api/pilot/requests/{request_id}/accept",
            headers=_buyer_headers(buyer_id),
            json={"purchase_within_days": 30, "new_vehicle": True, "contract_sha256": digest(contract())})
        assert accepted.status_code == 200, accepted.text

        checkout_response = client.post(
            f"/api/vehicle-requests/{request_id}/autopilot-payment-gate/checkout",
            headers=_buyer_headers(buyer_id),
            json={},
        )
        assert checkout_response.status_code == 200, checkout_response.text
        payment_gate = checkout_response.json()["payment_gate"]
        payment_id = int(payment_gate["activation_payment_id"])
        event = {
            "id": f"evt_legacy_plan_paid_{buyer_id}_{request_id}_{payment_id}",
            "type": "payment_intent.succeeded",
            "livemode": False,
            "data": {
                "object": {
                    "object": "payment_intent",
                    "id": f"pi_mock_autopilot_{payment_id}",
                    "status": "succeeded",
                    "amount": int(payment_gate["amount_cents"]),
                    "amount_received": int(payment_gate["amount_cents"]),
                    "currency": payment_gate["currency"],
                    "metadata": {
                        "activation_payment_id": str(payment_id),
                        "activation_request_id": str(activation_id),
                        "vehicle_request_id": str(request_id),
                        "buyer_id": str(buyer_id),
                        "beta_policy_version": payment_gate[
                            "beta_policy_version"
                        ],
                    },
                }
            },
        }
        body = json.dumps(event, separators=(",", ":")).encode("utf-8")
        webhook_response = client.post(
            "/api/webhooks/stripe/autopilot-activation",
            content=body,
            headers=_signed_webhook_headers(body, secret),
        )
        assert webhook_response.status_code == 200, webhook_response.text
        assert webhook_response.json()["payment_gate"]["status"] == "paid"

        plan_response = client.get(
            f"/api/vehicle-requests/{request_id}/autopilot-outreach-plan",
            headers=_buyer_headers(buyer_id),
        )
        assert plan_response.status_code == 200, plan_response.text
        plan = plan_response.json()
        assert plan["plan_status"] == "pending_approval"
        assert plan["dealer_count"] >= 1
        assert plan["approval_gate_status"] == GateStatus.PENDING.value

        if approve:
            approve_response = client.post(
                f"/api/vehicle-requests/{request_id}/autopilot-outreach-plan/approve",
                headers=_buyer_headers(buyer_id),
            )
            assert approve_response.status_code == 200, approve_response.text
            approved = approve_response.json()
            assert approved["plan_status"] == "approved"
            assert approved["approval_gate_status"] == GateStatus.APPROVED.value
            assert approved["dispatch_count"] == 0
            assert approved["external_provider_called"] is False

    return PaidOutreachPlanFixture(
        activation_id=activation_id,
        run_id=int(plan["outreach_run_id"]),
        target_set_id=int(plan["target_set_id"]),
        envelope_set_id=int(plan["envelope_set_id"]),
        approval_gate_id=int(plan["approval_gate_id"]),
    )


def _prepare_draft_and_authorization(
    client,
    *,
    buyer_id: int = 1,
    request_id: int = 1,
) -> tuple[int, int]:
    """Legacy helper: return the one pending outreach-plan gate."""
    plan = _prepare_paid_outreach_plan(
        client,
        buyer_id=buyer_id,
        request_id=request_id,
        approve=False,
    )
    return plan.activation_id, plan.approval_gate_id


def test_paid_activation_auto_builds_one_buyer_outreach_plan(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=False)

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            activation = await session.get(
                AutopilotActivationRequest,
                plan.activation_id,
            )
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            target_sets = (
                await session.execute(select(AutopilotDealerTargetSet))
            ).scalars().all()
            targets = (
                await session.execute(select(AutopilotDealerTarget))
            ).scalars().all()
            envelope_sets = (
                await session.execute(select(AutopilotTargetEnvelopeSet))
            ).scalars().all()
            envelopes = (
                await session.execute(select(AutopilotTargetEnvelope))
            ).scalars().all()
            product_events = (
                await session.execute(select(ProductEvent))
            ).scalars().all()
            audit_events = (
                await session.execute(select(AuditEvent))
            ).scalars().all()
            notification_deliveries = (
                await session.execute(select(BuyerNotificationDelivery))
            ).scalars().all()

        assert after_counts == before_counts
        assert activation.reviewed_by_operator_id is None
        assert len(gates) == 1
        assert gates[0].id == plan.approval_gate_id
        assert gates[0].gate_type == GateType.OUTBOUND_MESSAGE
        assert gates[0].status == GateStatus.PENDING
        assert gates[0].metadata_json["kind"] == "autopilot_dispatch_approval"
        assert len(target_sets) == len(envelope_sets) == 1
        assert len(targets) == len(envelopes) == 1
        assert target_sets[0].id == plan.target_set_id
        assert envelope_sets[0].id == plan.envelope_set_id
        assert "autopilot_outreach_plan_prepared" in {
            event.event_name for event in product_events
        }
        assert "autopilot.outreach_plan_prepared" in {
            event.event_type for event in audit_events
        }
        assert len(notification_deliveries) == 2
        by_type = {d.notification_type: d for d in notification_deliveries}
        assert by_type["payment_receipt"].source_entity_type == "autopilot_activation_payment"
        assert by_type["pending_approval"].source_entity_type == "approval_gate"
        assert (
            by_type["pending_approval"].source_entity_id
            == str(plan.approval_gate_id)
        )

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_single_plan_approval_mints_digest_without_stub_send(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()

        assert after_counts == before_counts
        assert gate.status == GateStatus.APPROVED
        assert len(digests) == 1
        assert digests[0].approval_gate_id == plan.approval_gate_id
        assert len(digests[0].approval_digest) == 64

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_legacy_buyer_authorization_routes_are_retired(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        legacy_view = client.get(
            "/api/vehicle-requests/1/autopilot-authorization",
            headers=_buyer_headers(1),
        )
        legacy_approve = client.post(
            "/api/vehicle-requests/1/autopilot-authorization/approve",
            headers=_buyer_headers(1),
        )
        combined = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert legacy_view.status_code == 404
        assert legacy_approve.status_code == 404
        assert combined.status_code == 200
        assert combined.json()["approval_gate_id"] == plan.approval_gate_id
        assert combined.json()["plan_status"] == "pending_approval"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_combined_plan_reject_and_cross_buyer_access_are_scoped(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        cross_view = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(2),
        )
        cross_approve = client.post(
            "/api/vehicle-requests/1/autopilot-outreach-plan/approve",
            headers=_buyer_headers(2),
        )
        rejected = client.post(
            "/api/vehicle-requests/1/autopilot-outreach-plan/reject",
            headers=_buyer_headers(1),
        )

        assert cross_view.status_code == 404
        assert cross_approve.status_code == 404
        assert rejected.status_code == 200
        assert rejected.json()["plan_status"] == "rejected"

        async with session_factory() as session:
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()
        assert gate.status == GateStatus.REJECTED
        assert digests == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
