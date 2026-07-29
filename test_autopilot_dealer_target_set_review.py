from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from packages.core.enums import GateStatus
from packages.db.models import ApprovalGate, AutopilotApprovalDigest
from services.api.security import reset_rate_limit_store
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


def _build_target_set(client) -> tuple[int, int, int]:
    """Legacy helper returning the auto-built, plan-approved target set."""
    plan = _prepare_paid_outreach_plan(client, approve=True)
    return plan.activation_id, plan.run_id, plan.target_set_id


def test_separate_target_set_review_routes_are_retired(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        admin_request = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        buyer_view = client.get(
            "/api/vehicle-requests/1/autopilot-target-set-review",
            headers=_buyer_headers(1),
        )
        buyer_approve = client.post(
            "/api/vehicle-requests/1/autopilot-target-set-review/approve",
            headers=_buyer_headers(1),
        )
        buyer_reject = client.post(
            "/api/vehicle-requests/1/autopilot-target-set-review/reject",
            headers=_buyer_headers(1),
        )
        combined = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert admin_request.status_code == 404
        assert buyer_view.status_code == 404
        assert buyer_approve.status_code == 404
        assert buyer_reject.status_code == 404
        assert combined.status_code == 200
        assert combined.json()["target_set_id"] == plan.target_set_id
        assert combined.json()["approval_gate_id"] == plan.approval_gate_id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_combined_plan_gate_covers_dealer_list_and_messages(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=False)
        view = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )
        payload = view.json()

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gates = (await session.execute(select(ApprovalGate))).scalars().all()

        assert after_counts == before_counts
        assert len(gates) == 1
        assert gates[0].id == plan.approval_gate_id
        assert gates[0].status == GateStatus.PENDING
        assert payload["dealer_count"] == 1
        assert len(payload["dealers"]) == 1
        assert payload["dealers"][0]["dealer_name"] == "Austin Toyota"
        assert payload["dealers"][0]["subject"]
        assert payload["dealers"][0]["body"]
        assert payload["target_otd"] == 41000
        assert payload["walk_away_otd"] == 42500

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_single_combined_approval_replaces_target_set_approval(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()

        assert gate.status == GateStatus.APPROVED
        assert len(digests) == 1
        assert digests[0].approval_gate_id == gate.id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
