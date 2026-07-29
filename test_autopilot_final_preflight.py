from __future__ import annotations

import asyncio

from sqlalchemy import select

from packages.core.enums import GateStatus
from packages.db.models import (
    ApprovalGate,
    AutopilotApprovalDigest,
    AutopilotPreflightReport,
    AutopilotOutreachRun,
)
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


def _prepare_approved_activation(client) -> tuple[int, int]:
    """Legacy helper backed by the paid, one-approval outreach plan."""
    plan = _prepare_paid_outreach_plan(client, approve=True)
    return plan.activation_id, plan.approval_gate_id


def test_paid_plan_auto_builds_preflight_and_staged_run(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            run = await session.get(AutopilotOutreachRun, plan.run_id)
            preflight = await session.get(
                AutopilotPreflightReport,
                run.preflight_report_id,
            )
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()

        assert after_counts == before_counts
        assert gate.status == GateStatus.APPROVED
        assert run.status == "staged"
        assert preflight.status == "passed"
        assert preflight.approval_gate_id == plan.approval_gate_id
        assert len(digests) == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_legacy_manual_preflight_route_is_retired(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        retired = client.post(
            f"/api/admin/autopilot-activations/{plan.activation_id}/run-final-preflight",
            headers=_admin_headers(),
        )
        buyer_attempt = client.post(
            f"/api/admin/autopilot-activations/{plan.activation_id}/run-final-preflight",
            headers=_buyer_headers(1),
        )
        combined = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert retired.status_code == 404
        assert buyer_attempt.status_code == 404
        assert combined.status_code == 200
        assert combined.json()["plan_status"] == "pending_approval"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pending_combined_plan_has_no_digest_or_outbound_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=False)

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()

        assert after_counts == before_counts
        assert gate.status == GateStatus.PENDING
        assert digests == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
