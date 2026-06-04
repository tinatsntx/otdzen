import asyncio

from sqlalchemy import select

import services.api.main as api_main
from packages.core.enums import GateStatus, GateType
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationRequest,
    AuditEvent,
    ContactDiscoveryAttempt,
    Conversation,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    ProductEvent,
    SmsBridgeState,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from packages.schemas.core import PolicyEvalResponse
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)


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


def _prepare_draft_and_authorization(client, *, buyer_id: int = 1, request_id: int = 1) -> tuple[int, int]:
    activation_response = client.post(f"/api/vehicle-requests/{request_id}/request-autopilot", headers=_buyer_headers(buyer_id))
    assert activation_response.status_code == 200
    activation_id = activation_response.json()["activation"]["id"]

    draft_response = client.post(
        f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
        headers=_admin_headers(),
    )
    assert draft_response.status_code == 200
    assert draft_response.json()["kickoff_plan_json"]["kickoff_draft_packet"]["draft_status"] == "prepared"

    authorization_response = client.post(
        f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
        headers=_admin_headers(),
    )
    assert authorization_response.status_code == 200
    authorization = authorization_response.json()["kickoff_plan_json"]["autopilot_authorization"]
    return activation_id, authorization["approval_gate_id"]


def test_buyer_activation_auto_authorizes_policy_safe_outreach_without_gate_or_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        duplicate = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        authorization_view = client.get("/api/vehicle-requests/1/autopilot-authorization", headers=_buyer_headers(1))

        assert response.status_code == 200
        assert duplicate.status_code == 200
        assert authorization_view.status_code == 200
        activation_id = response.json()["activation"]["id"]
        assert response.json()["activation"]["status"] == "kickoff_plan_prepared"
        assert duplicate.json()["activation"]["id"] == activation_id
        assert duplicate.json()["activation"]["status"] == "kickoff_plan_prepared"
        assert authorization_view.json()["authorization_status"] == "policy_safe_outreach_ready"
        assert authorization_view.json()["approval_gate_id"] is None

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            activation = await session.get(AutopilotActivationRequest, activation_id)
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert gates == []
            assert activation.reviewed_by_operator_id is None
            plan = activation.kickoff_plan_json
            assert plan["kickoff_draft_packet"]["draft_status"] == "prepared"
            assert plan["automated_policy_review"]["status"] == "policy_safe_outreach_ready"
            assert plan["automated_policy_review"]["approval_gate_id"] is None
            assert plan["automated_policy_review"]["manual_operator_review_required"] is False
            assert plan["autopilot_authorization"]["status"] == "policy_safe_outreach_ready"
            assert plan["autopilot_authorization"]["approval_gate_id"] is None
            assert plan["autopilot_authorization"]["reviewed_by"] == "ai_policy_pipeline"
            assert plan["autopilot_authorization"]["outreach_triggered"] is False
            assert [event.event_name for event in product_events].count("autopilot_automated_policy_review_policy_safe") == 1
            assert [event.event_type for event in audit_events].count("autopilot.automated_policy_review_policy_safe") == 1
            product_payload = [
                event.properties_json
                for event in product_events
                if event.event_name == "autopilot_automated_policy_review_policy_safe"
            ][0]
            assert "body_text" not in product_payload
            assert product_payload["outbound_records_created"] is False
            assert product_payload["manual_operator_review_required"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_policy_required_activation_creates_buyer_approval_gate_without_operator_review_or_outbound_records(monkeypatch):
    async def policy_requires_buyer_approval(*_args, **_kwargs):
        return PolicyEvalResponse(
            allowed=True,
            requires_buyer_approval=True,
            gate_required=GateType.DEPOSIT.value,
            reason="Buyer approval required by policy test.",
            severity="review",
            matched_terms=["policy sensitive"],
            blocked_terms=[],
            reasons=["buyer_approval_required"],
        )

    monkeypatch.setattr(api_main.policy_service, "evaluate_outbound_message", policy_requires_buyer_approval)

    async def scenario(session_factory):
        client = _client()

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        authorization_view = client.get("/api/vehicle-requests/1/autopilot-authorization", headers=_buyer_headers(1))

        assert response.status_code == 200
        assert authorization_view.status_code == 200
        activation_id = response.json()["activation"]["id"]
        assert response.json()["activation"]["status"] == "kickoff_plan_prepared"
        assert authorization_view.json()["authorization_status"] == "pending_policy_buyer_approval"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            activation = await session.get(AutopilotActivationRequest, activation_id)
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert activation.reviewed_by_operator_id is None
            assert len(gates) == 1
            gate = gates[0]
            gate_id = gate.id
            assert gate.gate_type == GateType.DEPOSIT
            assert gate.status == GateStatus.PENDING
            assert gate.metadata_json["kind"] == "autopilot_policy_required_buyer_approval"
            assert gate.metadata_json["outreach_triggered"] is False
            assert gate.metadata_json["outbound_records_created"] is False
            assert "body_text" not in gate.metadata_json
            plan = activation.kickoff_plan_json
            assert plan["kickoff_draft_packet"]["draft_status"] == "prepared"
            assert plan["automated_policy_review"]["status"] == "pending_policy_buyer_approval"
            assert plan["automated_policy_review"]["approval_gate_id"] == gate.id
            assert plan["autopilot_authorization"]["status"] == "pending_policy_buyer_approval"
            assert plan["autopilot_authorization"]["approval_gate_id"] == gate.id
            assert plan["autopilot_authorization"]["scope_summary"]["requires_buyer_approval"] is True
            assert [event.event_name for event in product_events].count("autopilot_automated_policy_review_approval_required") == 1
            assert [event.event_type for event in audit_events].count("autopilot.automated_policy_review_approval_required") == 1

        operator_approval = client.post(
            f"/api/approvals/{gate_id}/resolve",
            headers=_admin_headers(),
            json={"action": "approve", "reason": "admin should not clear buyer-only autopilot policy gate"},
        )
        buyer_approval = client.post(
            f"/api/approvals/{gate_id}/resolve",
            headers=_buyer_headers(1),
            json={"action": "approve", "reason": "buyer approval for policy-sensitive action"},
        )

        assert operator_approval.status_code == 401
        assert buyer_approval.status_code == 200
        assert buyer_approval.json()["new_status"] == GateStatus.APPROVED.value

        async with session_factory() as session:
            final_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            activation = await session.get(AutopilotActivationRequest, activation_id)

            assert final_counts == before_counts
            assert gate.status == GateStatus.APPROVED
            assert activation.kickoff_plan_json["autopilot_authorization"]["status"] == "approved_no_outreach_started"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_request_buyer_authorization_requires_operator_and_prepared_draft(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        activation_id = activation_response.json()["activation"]["id"]

        no_operator = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
            headers=_buyer_headers(1),
        )
        missing_activation = client.post(
            "/api/admin/autopilot-activations/999/request-buyer-authorization",
            headers=_admin_headers(),
        )
        async with session_factory() as session:
            session.add(
                AutopilotActivationRequest(
                    id=99,
                    buyer_id=2,
                    vehicle_request_id=2,
                    status="ready_for_operator_review",
                    readiness_snapshot_json={"ready": True},
                    requested_by_buyer_id=2,
                    kickoff_plan_json={},
                )
            )
            await session.commit()

        no_draft = client.post(
            "/api/admin/autopilot-activations/99/request-buyer-authorization",
            headers=_admin_headers(),
        )

        assert no_operator.status_code == 403
        assert no_draft.status_code == 400
        assert missing_activation.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_views_and_approves_authorization_without_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, gate_id = _prepare_draft_and_authorization(client)

        pending = client.get("/api/vehicle-requests/1/autopilot-authorization", headers=_buyer_headers(1))
        assert pending.status_code == 200
        assert pending.json()["authorization_status"] == "pending_buyer_authorization"
        assert pending.json()["approval_gate_id"] == gate_id
        assert "No dealer has been contacted yet" in pending.json()["buyer_safe_explanation"]
        assert "body_preview" in pending.json()["draft_summary"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        approved = client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(1))
        assert approved.status_code == 200
        assert approved.json()["authorization_status"] == "approved_no_outreach_started"
        assert approved.json()["scope_summary"]["outreach_triggered"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert gate.status == GateStatus.APPROVED
            assert "autopilot_authorization_approved" in [event.event_name for event in product_events]
            assert "autopilot.authorization_approved" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_reject_and_cross_buyer_access_are_scoped(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, gate_id = _prepare_draft_and_authorization(client)

        cross_view = client.get("/api/vehicle-requests/1/autopilot-authorization", headers=_buyer_headers(2))
        cross_approve = client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(2))
        assert cross_view.status_code == 404
        assert cross_approve.status_code == 404

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        rejected = client.post("/api/vehicle-requests/1/autopilot-authorization/reject", headers=_buyer_headers(1))
        assert rejected.status_code == 200
        assert rejected.json()["authorization_status"] == "rejected_or_on_hold"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            assert after_counts == before_counts
            assert gate.status == GateStatus.REJECTED

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_generic_approval_resolution_records_autopilot_decision(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, gate_id = _prepare_draft_and_authorization(client)

        response = client.post(f"/api/approvals/{gate_id}/approve", headers=_buyer_headers(1))
        assert response.status_code == 200

        async with session_factory() as session:
            gate = await session.get(ApprovalGate, gate_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert gate.status == GateStatus.APPROVED
            assert "autopilot_authorization_approved" in [event.event_name for event in product_events]
            assert "autopilot.authorization_approved" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
