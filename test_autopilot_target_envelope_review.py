from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from packages.core.enums import GateStatus
from packages.db.models import (
    ApprovalGate,
    AutopilotApprovalDigest,
    AutopilotTargetEnvelope,
)
from services.api.security import reset_rate_limit_store
from services.orchestrator.autopilot_dispatch_executor import (
    StubEmailTransport,
    execute_autopilot_stub_run,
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
    _seed_verified_pilot_context,
)


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _prepare_envelope_set(client) -> tuple[int, int, int, int]:
    """Legacy helper returning the auto-built, plan-approved envelope set."""
    plan = _prepare_paid_outreach_plan(client, approve=True)
    return (
        plan.activation_id,
        plan.run_id,
        plan.target_set_id,
        plan.envelope_set_id,
    )


def test_separate_envelope_review_routes_are_retired(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        admin_request = client.post(
            f"/api/admin/autopilot-target-envelope-sets/{plan.envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        buyer_view = client.get(
            "/api/vehicle-requests/1/autopilot-target-envelope-review",
            headers=_buyer_headers(1),
        )
        buyer_approve = client.post(
            "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
            headers=_buyer_headers(1),
        )
        buyer_reject = client.post(
            "/api/vehicle-requests/1/autopilot-target-envelope-review/reject",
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
        assert combined.json()["envelope_set_id"] == plan.envelope_set_id
        assert combined.json()["approval_gate_id"] == plan.approval_gate_id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_combined_plan_has_one_gate_for_exact_first_email(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)
        response = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["dealer_count"] == 1
        dealer = payload["dealers"][0]
        assert dealer["recipient"] == "sales@austintoyota.example"
        assert dealer["subject"]
        assert dealer["body"]

        async with session_factory() as session:
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
        assert len(gates) == 1
        assert gates[0].id == plan.approval_gate_id
        assert gates[0].status == GateStatus.PENDING

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_plan_edit_after_approval_invalidates_old_digest(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)
            envelope = (
                await session.execute(
                    select(AutopilotTargetEnvelope).where(
                        AutopilotTargetEnvelope.envelope_set_id
                        == plan.envelope_set_id
                    )
                )
            ).scalar_one()
            envelope.body_preview = (
                f"{envelope.body_preview}\nChanged after buyer review."
            )
            await session.commit()

        async with session_factory() as session:
            result = await execute_autopilot_stub_run(
                session,
                outreach_run_id=plan.run_id,
                transport=StubEmailTransport(),
            )

        assert result.status == "blocked"
        assert "approval_digest_mismatch" in str(result.blocked_reason)
        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()
        assert after_counts == before_counts
        assert gate.status == GateStatus.APPROVED
        assert len(digests) == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_verified_pilot_context, scenario))


def test_single_plan_approval_persists_one_immutable_digest(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()
        assert len(digests) == 1
        assert digests[0].approval_gate_id == plan.approval_gate_id
        assert digests[0].outreach_run_id == plan.run_id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
