import asyncio

from sqlalchemy import select

import services.api.main as api_main
from services.messaging.template_registry import AUTOPILOT_KICKOFF_TEMPLATE_ID, AUTOPILOT_KICKOFF_TEMPLATE_VERSION
from packages.core.enums import FinanceMode, RequestStatus
from packages.db.models import (
    AuditEvent,
    AutopilotActivationRequest,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    ProductEvent,
    SmsBridgeState,
    VehicleRequest,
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


def test_prepare_kickoff_draft_persists_policy_checked_packet_without_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers=_admin_headers(),
        )
        duplicate = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        assert duplicate.status_code == 200
        payload = response.json()
        packet = payload["kickoff_plan_json"]["kickoff_draft_packet"]
        assert packet["draft_status"] == "prepared"
        assert packet["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert packet["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert packet["template_purpose"] == "first dealer outreach draft requesting itemized OTD quote"
        assert packet["template_risk_level"] == "outbound_preparation"
        assert packet["requires_policy_check"] is True
        assert packet["draft_fingerprint"].startswith("sha256:")
        assert packet["policy_checked_template_id"] == packet["template_id"]
        assert packet["policy_checked_template_version"] == packet["template_version"]
        assert packet["policy_checked_draft_fingerprint"] == packet["draft_fingerprint"]
        assert packet["policy_decision_json"]["policy_checked_draft_fingerprint"] == packet["draft_fingerprint"]
        assert packet["template_inputs_summary"]["activation_request_id"] == activation_id
        assert packet["forbidden_side_effects_confirmed"] is True
        assert packet["policy_decision_json"]["allowed"] is True
        assert "authorized automated vehicle purchase agent" in packet["body_text"]
        assert "itemized out-the-door quote" in packet["body_text"]
        assert "VIN or stock number" in packet["body_text"]
        assert "Dealer-installed products" in packet["body_text"]
        assert "Final total out-the-door amount" in packet["body_text"]
        assert duplicate.json()["kickoff_plan_json"]["kickoff_draft_packet"]["prepared_at"] == packet["prepared_at"]
        assert duplicate.json()["kickoff_plan_json"]["kickoff_draft_packet"]["draft_fingerprint"] == packet["draft_fingerprint"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert [event.event_name for event in product_events].count("autopilot_automated_policy_review_policy_safe") == 1
            assert [event.event_name for event in product_events].count("autopilot_kickoff_draft_prepared") == 0
            assert [event.event_type for event in audit_events].count("autopilot.automated_policy_review_policy_safe") == 1
            product_payload = [
                event.properties_json
                for event in product_events
                if event.event_name == "autopilot_automated_policy_review_policy_safe"
            ][0]
            assert "body_text" not in product_payload
            assert product_payload["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
            assert product_payload["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
            assert product_payload["draft_fingerprint"] == packet["draft_fingerprint"]
            assert product_payload["outbound_records_created"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_prepare_kickoff_draft_is_operator_protected(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        activation_id = activation_response.json()["activation"]["id"]

        blocked = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers={"x-otdzen-internal-key": "topsecret"},
        )
        missing = client.post("/api/admin/autopilot-activations/999/prepare-kickoff-draft", headers=_admin_headers())

        assert blocked.status_code == 403
        assert missing.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_prepare_kickoff_draft_records_policy_block_without_outbound_records(monkeypatch):
    async def blocked_policy(*_args, **_kwargs):
        return PolicyEvalResponse(
            allowed=False,
            requires_buyer_approval=True,
            gate_required="unsupported_savings_claim",
            reason="Policy test block",
            severity="block",
            matched_terms=["lowest price"],
            blocked_terms=["lowest price"],
            reasons=["unsupported_savings_claim"],
        )

    monkeypatch.setattr(api_main.policy_service, "evaluate_outbound_message", blocked_policy)

    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        packet = response.json()["kickoff_plan_json"]["kickoff_draft_packet"]
        assert packet["draft_status"] == "blocked"
        assert packet["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert packet["policy_checked_draft_fingerprint"] == packet["draft_fingerprint"]
        assert packet["policy_decision_json"]["allowed"] is False
        assert packet["policy_decision_json"]["policy_checked_template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert packet["blocking_reasons"] == ["unsupported_savings_claim"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_automated_policy_review_blocked" in [event.event_name for event in product_events]
            assert "autopilot.automated_policy_review_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_prepare_kickoff_draft_handles_missing_context(monkeypatch):
    async def seed_missing_context(session) -> None:
        session.add_all(
            [
                Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
                VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Austin",
                    make="Toyota",
                    model="RAV4",
                    trim="",
                    year_range=None,
                    drivetrain="AWD",
                    msrp_cap=43000,
                    target_otd=41000,
                    walk_away_otd=42500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                ),
                AutopilotActivationRequest(
                    id=1,
                    buyer_id=1,
                    vehicle_request_id=1,
                    status="ready_for_operator_review",
                    readiness_snapshot_json={"ready": False, "blocking_reasons": ["Missing vehicle identity."]},
                    requested_by_buyer_id=1,
                    kickoff_plan_json={},
                ),
            ]
        )
        await session.flush()

    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post("/api/admin/autopilot-activations/1/prepare-kickoff-draft", headers=_admin_headers())
        assert response.status_code == 200
        packet = response.json()["kickoff_plan_json"]["kickoff_draft_packet"]
        assert packet["draft_status"] == "missing_context"
        assert packet["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert packet["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert packet["draft_fingerprint"].startswith("sha256:")
        assert any("vehicle year" in reason for reason in packet["blocking_reasons"])
        assert any("dealer context" in reason for reason in packet["blocking_reasons"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_kickoff_draft_missing_context" in [event.event_name for event in product_events]
            assert "autopilot.kickoff_draft_missing_context" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, seed_missing_context, scenario))
