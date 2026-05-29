import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import (
    AuditEvent,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    ProductEvent,
)
from packages.schemas.core import PolicyEvalResponse
from services.api.security import reset_rate_limit_store
from services.orchestrator import autopilot_envelopes
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_dealer_target_set_review import _build_target_set


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _approve_target_set_review(client, target_set_id: int) -> None:
    requested = client.post(
        f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
        headers=_admin_headers(),
    )
    assert requested.status_code == 200, requested.text
    approved = client.post("/api/vehicle-requests/1/autopilot-target-set-review/approve", headers=_buyer_headers(1))
    assert approved.status_code == 200, approved.text
    assert approved.json()["review_status"] == "approved"


def test_operator_prepares_target_envelopes_idempotently_without_outbound_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        _approve_target_set_review(client, target_set_id)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        payload = first.json()
        duplicate = second.json()
        assert duplicate["id"] == payload["id"]
        assert payload["status"] == "prepared"
        assert payload["envelope_count"] == 1
        assert payload["prepared_count"] == 1
        assert payload["blocked_count"] == 0
        assert payload["forbidden_side_effects_confirmed"] is True
        assert payload["side_effect_counts_json"]["all_zero"] is True
        envelope = payload["envelopes"][0]
        assert envelope["dealer_name"] == "Austin Toyota"
        assert envelope["status"] == "prepared"
        assert envelope["policy_decision_json"]["allowed"] is True
        assert envelope["policy_decision_json"]["policy_checked_draft_fingerprint"] == envelope["draft_fingerprint"]
        assert envelope["launch_eligibility_status"] == "eligible"
        assert envelope["metadata_json"]["outreach_triggered"] is False
        assert envelope["metadata_json"]["message_created"] is False
        assert envelope["metadata_json"]["email_sent"] is False
        assert "sales@austintoyota.example" not in str(payload)

        by_target_set = client.get(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes",
            headers=_admin_headers(),
        )
        by_envelope_set = client.get(
            f"/api/admin/autopilot-target-envelope-sets/{payload['id']}",
            headers=_admin_headers(),
        )
        assert by_target_set.status_code == 200
        assert by_envelope_set.status_code == 200
        assert by_target_set.json()["id"] == payload["id"]
        assert by_envelope_set.json()["id"] == payload["id"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            envelope_sets = (await session.execute(select(AutopilotTargetEnvelopeSet))).scalars().all()
            envelopes = (await session.execute(select(AutopilotTargetEnvelope))).scalars().all()
            product_events = (
                await session.execute(
                    select(ProductEvent).where(ProductEvent.event_name == "autopilot_target_envelope_set_prepared")
                )
            ).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(AuditEvent.event_type == "autopilot.target_envelope_set_prepared")
                )
            ).scalars().all()

            assert after_counts == before_counts
            assert len(envelope_sets) == 1
            assert len(envelopes) == 1
            assert len(product_events) == 1
            assert len(audit_events) == 1
            assert product_events[0].properties_json["outbound_records_created"] is False
            assert audit_events[0].payload_json["emails_sent"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_target_envelope_prepare_requires_approved_buyer_target_set_review(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )

        assert response.status_code == 400, response.text
        assert "approved" in response.json()["detail"].lower()
        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            envelope_sets = (await session.execute(select(AutopilotTargetEnvelopeSet))).scalars().all()
            assert after_counts == before_counts
            assert envelope_sets == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_target_envelope_policy_block_persists_blocked_preview_without_sending(monkeypatch):
    async def blocked_policy(**_kwargs):
        return PolicyEvalResponse(
            allowed=False,
            requires_buyer_approval=True,
            gate_required="unsupported_savings_claim",
            reason="Regression policy block for target envelope preview.",
            severity="block",
            blocked_terms=["best deal"],
            reasons=["regression_policy_block"],
            audit_payload={"channel": "email_draft_review"},
        )

    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        _approve_target_set_review(client, target_set_id)
        monkeypatch.setattr(autopilot_envelopes.policy_service, "evaluate_outbound_message", blocked_policy)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["blocked_count"] == 1
        assert payload["envelopes"][0]["status"] == "blocked"
        assert payload["envelopes"][0]["policy_decision_json"]["allowed"] is False
        assert "Regression policy block" in " ".join(payload["envelopes"][0]["blocking_reasons_json"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (
                await session.execute(
                    select(ProductEvent).where(ProductEvent.event_name == "autopilot_target_envelope_set_blocked")
                )
            ).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(AuditEvent.event_type == "autopilot.target_envelope_set_blocked")
                )
            ).scalars().all()
            assert after_counts == before_counts
            assert len(product_events) == 1
            assert len(audit_events) == 1
            assert product_events[0].properties_json["outreach_triggered"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_target_envelope_routes_require_operator_auth(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        _approve_target_set_review(client, target_set_id)

        unauthenticated_prepare = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare"
        )
        buyer_prepare = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_buyer_headers(1),
        )
        missing_get = client.get("/api/admin/autopilot-target-envelope-sets/999", headers=_admin_headers())

        assert unauthenticated_prepare.status_code in {401, 403}
        assert buyer_prepare.status_code == 403
        assert missing_get.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
