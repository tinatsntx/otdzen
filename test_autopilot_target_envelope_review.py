import asyncio

import pytest
from sqlalchemy import select

from packages.core.enums import GateStatus, GateType
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotApprovalDigest,
    Dealer,
    ProductEvent,
)
from services.api.security import reset_rate_limit_store
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_dealer_target_set_review import _build_target_set
from test_autopilot_target_envelopes import _approve_target_set_review


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _prepare_envelope_set(client) -> tuple[int, int, int, int]:
    activation_id, run_id, target_set_id = _build_target_set(client)
    _approve_target_set_review(client, target_set_id)
    response = client.post(
        f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
        headers=_admin_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "prepared"
    assert payload["prepared_count"] >= 1
    return activation_id, run_id, target_set_id, payload["id"]


def test_operator_requests_target_envelope_buyer_review_idempotently_without_outbound_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, _target_set_id, envelope_set_id = _prepare_envelope_set(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["buyer_review_status"] == "pending_buyer"
        assert second_payload["approval_gate_id"] == first_payload["approval_gate_id"]
        assert first_payload["approval_gate_status"] == "pending"
        assert first_payload["prepared_count"] >= 1

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            product_events = (
                await session.execute(
                    select(ProductEvent).where(
                        ProductEvent.event_name == "autopilot_target_envelope_review_requested"
                    )
                )
            ).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(
                        AuditEvent.event_type == "autopilot.target_envelope_review_requested"
                    )
                )
            ).scalars().all()

            assert after_counts == before_counts
            review_gates = [
                gate
                for gate in gates
                if (gate.metadata_json or {}).get("kind") == "autopilot_target_envelope_review"
            ]
            assert len(review_gates) == 1
            gate = review_gates[0]
            assert gate.gate_type == GateType.OUTBOUND_MESSAGE
            assert gate.status == GateStatus.PENDING
            assert gate.metadata_json["envelope_set_id"] == envelope_set_id
            assert gate.metadata_json["outbound_records_created"] is False
            digest_metadata = gate.metadata_json["dispatch_approval"]
            assert digest_metadata["kind"] == "autopilot_dispatch_approval"
            assert len(digest_metadata["approval_digest"]) == 64
            assert digest_metadata["raw_contact_value_included"] is False
            assert digest_metadata["raw_message_subject_included"] is False
            assert digest_metadata["raw_message_body_included"] is False
            assert "sales@austintoyota.example" not in str(gate.metadata_json)
            assert len(product_events) == 1
            assert len(audit_events) == 1
            assert product_events[0].properties_json["outbound_records_created"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_views_and_approves_target_envelope_review_without_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, _target_set_id, envelope_set_id = _prepare_envelope_set(client)
        requested = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        assert requested.status_code == 200, requested.text
        gate_id = requested.json()["approval_gate_id"]

        pending = client.get("/api/vehicle-requests/1/autopilot-target-envelope-review", headers=_buyer_headers(1))
        cross_view = client.get("/api/vehicle-requests/1/autopilot-target-envelope-review", headers=_buyer_headers(2))
        cross_approve = client.post(
            "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
            headers=_buyer_headers(2),
        )

        assert pending.status_code == 200
        payload = pending.json()
        assert payload["review_status"] == "pending_buyer"
        assert payload["approval_gate_id"] == gate_id
        assert payload["envelope_set_id"] == envelope_set_id
        assert payload["prepared_count"] >= 1
        assert "No dealer has been contacted yet" in payload["buyer_safe_explanation"]
        assert "does not send email" in payload["buyer_safe_explanation"]
        assert "sales@austintoyota.example" not in str(payload)
        assert cross_view.status_code == 404
        assert cross_approve.status_code == 404

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        approved = client.post(
            "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
            headers=_buyer_headers(1),
        )

        assert approved.status_code == 200, approved.text
        assert approved.json()["review_status"] == "approved"
        assert approved.json()["envelope_count"] >= 1

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            digest_records = (
                await session.execute(
                    select(AutopilotApprovalDigest).where(
                        AutopilotApprovalDigest.approval_gate_id == gate_id
                    )
                )
            ).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert gate.status == GateStatus.APPROVED
            assert len(digest_records) == 1
            assert digest_records[0].approval_digest == (
                gate.metadata_json["dispatch_approval"]["approval_digest"]
            )
            assert digest_records[0].approved_at == gate.decided_at
            assert "autopilot_target_envelope_review_approved" in [event.event_name for event in product_events]
            assert "autopilot.target_envelope_review_approved" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_rejects_target_envelope_review_without_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, _target_set_id, envelope_set_id = _prepare_envelope_set(client)
        requested = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        assert requested.status_code == 200, requested.text
        gate_id = requested.json()["approval_gate_id"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        rejected = client.post(
            "/api/vehicle-requests/1/autopilot-target-envelope-review/reject",
            headers=_buyer_headers(1),
        )

        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["review_status"] == "rejected"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, gate_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert gate.status == GateStatus.REJECTED
            assert "autopilot_target_envelope_review_rejected" in [event.event_name for event in product_events]
            assert "autopilot.target_envelope_review_rejected" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_approval_rejects_recipient_change_after_review_request(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, _run_id, _target_set_id, envelope_set_id = (
            _prepare_envelope_set(client)
        )
        requested = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        assert requested.status_code == 200, requested.text

        async with session_factory() as session:
            dealer = (await session.execute(select(Dealer))).scalars().first()
            assert dealer is not None
            dealer.contact_email = "changed-recipient@example-dealer.test"
            await session.commit()

        approved = client.post(
            "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
            headers=_buyer_headers(1),
        )

        assert approved.status_code == 409, approved.text
        assert "changed" in approved.json()["detail"].lower()
        async with session_factory() as session:
            assert (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all() == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_target_envelope_review_requires_prepared_envelopes_and_active_staged_run(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, target_set_id = _build_target_set(client)
        _approve_target_set_review(client, target_set_id)

        no_envelopes = client.get("/api/vehicle-requests/1/autopilot-target-envelope-review", headers=_buyer_headers(1))
        missing_admin = client.post(
            "/api/admin/autopilot-target-envelope-sets/999/request-buyer-review",
            headers=_admin_headers(),
        )
        buyer_admin = client.post(
            "/api/admin/autopilot-target-envelope-sets/999/request-buyer-review",
            headers=_buyer_headers(1),
        )
        assert no_envelopes.status_code == 200
        assert no_envelopes.json()["review_status"] == "not_available"
        assert missing_admin.status_code == 404
        assert buyer_admin.status_code == 403

        envelope_response = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )
        assert envelope_response.status_code == 200, envelope_response.text
        envelope_set_id = envelope_response.json()["id"]

        cancel_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/cancel",
            headers=_admin_headers(),
            json={"cancel_reason": "Regression test cancellation before envelope review."},
        )
        assert cancel_response.status_code == 200, cancel_response.text

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        stale_request = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )

        assert stale_request.status_code == 400, stale_request.text
        assert "staged" in stale_request.json()["detail"].lower()
        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
