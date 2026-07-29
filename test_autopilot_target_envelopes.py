from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import (
    AuditEvent,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    ProductEvent,
)
from services.api.security import reset_rate_limit_store
from services.messaging.templates import DISCLOSURE_FOOTER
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


def _approve_target_set_review(client, target_set_id: int) -> None:
    """Legacy compatibility assertion for the one approved plan gate."""
    response = client.get(
        "/api/vehicle-requests/1/autopilot-outreach-plan",
        headers=_buyer_headers(1),
    )
    assert response.status_code == 200, response.text
    assert response.json()["target_set_id"] == target_set_id
    assert response.json()["plan_status"] == "approved"


def test_paid_plan_auto_prepares_exact_email_envelopes(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=False)
        duplicate = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert duplicate.status_code == 200
        assert duplicate.json()["envelope_set_id"] == plan.envelope_set_id

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            envelope_sets = (
                await session.execute(select(AutopilotTargetEnvelopeSet))
            ).scalars().all()
            envelopes = (
                await session.execute(select(AutopilotTargetEnvelope))
            ).scalars().all()
            product_events = (
                await session.execute(
                    select(ProductEvent).where(
                        ProductEvent.event_name
                        == "autopilot_target_envelope_set_prepared"
                    )
                )
            ).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(
                        AuditEvent.event_type
                        == "autopilot.target_envelope_set_prepared"
                    )
                )
            ).scalars().all()

        assert after_counts == before_counts
        assert len(envelope_sets) == 1
        assert len(envelopes) == 1
        assert envelope_sets[0].id == plan.envelope_set_id
        assert envelope_sets[0].status == "prepared"
        assert envelopes[0].status == "prepared"
        assert envelopes[0].policy_decision_json["allowed"] is True
        assert envelopes[0].subject_preview
        assert DISCLOSURE_FOOTER in envelopes[0].body_preview
        assert len(product_events) == 1
        assert len(audit_events) == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_manual_envelope_prepare_route_is_retired(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        retired = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )
        buyer_attempt = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/target-envelopes/prepare",
            headers=_buyer_headers(1),
        )
        combined = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert retired.status_code == 404
        assert buyer_attempt.status_code == 404
        assert combined.status_code == 200
        assert combined.json()["envelope_set_id"] == plan.envelope_set_id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_auto_prepared_envelope_review_contains_exact_disclosed_body(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)
        response = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["envelope_set_id"] == plan.envelope_set_id
        dealer = payload["dealers"][0]
        assert dealer["channel"] == "email"
        assert dealer["recipient"] == "sales@austintoyota.example"
        assert dealer["subject"]
        assert DISCLOSURE_FOOTER in dealer["body"]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
