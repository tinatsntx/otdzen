import asyncio

import pytest
from sqlalchemy import select

from packages.core.enums import GateStatus, GateType
from packages.db.models import ApprovalGate, AuditEvent, ProductEvent
from services.api.security import reset_rate_limit_store
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_dealer_target_set import _stage_ready_run


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _build_target_set(client) -> tuple[int, int, int]:
    activation_id, run_id = _stage_ready_run(client)
    response = client.post(
        f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
        headers=_admin_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    return activation_id, run_id, payload["id"]


def test_operator_requests_target_set_buyer_review_idempotently_without_outbound_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["buyer_review_status"] == "pending_buyer"
        assert second_payload["approval_gate_id"] == first_payload["approval_gate_id"]
        assert first_payload["approval_gate_status"] == "pending"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            product_events = (
                await session.execute(
                    select(ProductEvent).where(
                        ProductEvent.event_name == "autopilot_dealer_target_set_review_requested"
                    )
                )
            ).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(
                        AuditEvent.event_type == "autopilot.dealer_target_set_review_requested"
                    )
                )
            ).scalars().all()

            assert after_counts == before_counts
            review_gates = [
                gate
                for gate in gates
                if (gate.metadata_json or {}).get("kind") == "autopilot_dealer_target_set_review"
            ]
            assert len(review_gates) == 1
            gate = review_gates[0]
            assert gate.gate_type == GateType.OUTBOUND_MESSAGE
            assert gate.status == GateStatus.PENDING
            assert gate.metadata_json["target_set_id"] == target_set_id
            assert gate.metadata_json["outbound_records_created"] is False
            assert "sales@austintoyota.example" not in str(gate.metadata_json)
            assert len(product_events) == 1
            assert len(audit_events) == 1
            assert product_events[0].properties_json["outbound_records_created"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_views_and_approves_target_set_review_without_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        requested = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        assert requested.status_code == 200, requested.text
        gate_id = requested.json()["approval_gate_id"]

        pending = client.get("/api/vehicle-requests/1/autopilot-target-set-review", headers=_buyer_headers(1))
        cross_view = client.get("/api/vehicle-requests/1/autopilot-target-set-review", headers=_buyer_headers(2))
        cross_approve = client.post(
            "/api/vehicle-requests/1/autopilot-target-set-review/approve",
            headers=_buyer_headers(2),
        )

        assert pending.status_code == 200
        assert pending.json()["review_status"] == "pending_buyer"
        assert pending.json()["approval_gate_id"] == gate_id
        assert pending.json()["target_set_id"] == target_set_id
        assert "No dealer has been contacted yet" in pending.json()["buyer_safe_explanation"]
        assert "sales@austintoyota.example" not in str(pending.json())
        assert cross_view.status_code == 404
        assert cross_approve.status_code == 404

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        approved = client.post("/api/vehicle-requests/1/autopilot-target-set-review/approve", headers=_buyer_headers(1))

        assert approved.status_code == 200, approved.text
        assert approved.json()["review_status"] == "approved"
        assert approved.json()["target_count"] == 1

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert gate.status == GateStatus.APPROVED
            assert "autopilot_dealer_target_set_review_approved" in [event.event_name for event in product_events]
            assert "autopilot.dealer_target_set_review_approved" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_rejects_target_set_review_without_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, target_set_id = _build_target_set(client)
        requested = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        assert requested.status_code == 200, requested.text
        gate_id = requested.json()["approval_gate_id"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        rejected = client.post("/api/vehicle-requests/1/autopilot-target-set-review/reject", headers=_buyer_headers(1))

        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["review_status"] == "rejected"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert gate.status == GateStatus.REJECTED
            assert "autopilot_dealer_target_set_review_rejected" in [event.event_name for event in product_events]
            assert "autopilot.dealer_target_set_review_rejected" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_target_set_review_requires_existing_target_set_and_buyer_scope(monkeypatch):
    async def scenario(_session_factory):
        client = _client()

        no_target_set = client.get("/api/vehicle-requests/1/autopilot-target-set-review", headers=_buyer_headers(1))
        missing_admin = client.post(
            "/api/admin/autopilot-dealer-target-sets/999/request-buyer-review",
            headers=_admin_headers(),
        )
        buyer_admin = client.post(
            "/api/admin/autopilot-dealer-target-sets/999/request-buyer-review",
            headers=_buyer_headers(1),
        )
        unauthenticated = client.get("/api/vehicle-requests/1/autopilot-target-set-review")

        assert no_target_set.status_code == 200
        assert no_target_set.json()["review_status"] == "not_available"
        assert missing_admin.status_code == 404
        assert buyer_admin.status_code == 403
        assert unauthenticated.status_code in {401, 403}

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
