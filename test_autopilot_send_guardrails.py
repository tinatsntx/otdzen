from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest
from sqlalchemy import func, select

from packages.core.enums import GateStatus
from packages.db.models import (
    ApprovalGate,
    AutopilotApprovalDigest,
    AutopilotDispatch,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
    AutopilotOutreachRun,
    Conversation,
    EmailDeliveryEvent,
    Message,
)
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
    _seed_verified_pilot_context,
)


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


async def _assert_no_forbidden_outbound_delta(
    session_factory,
    *,
    label: str,
    operation: Callable[[], object],
    expected_status: int = 200,
):
    async with session_factory() as session:
        before_counts = await _channel_record_counts(session)

    response = operation()
    assert response.status_code == expected_status, (
        f"{label} returned {response.status_code}: {response.text}"
    )

    async with session_factory() as session:
        after_counts = await _channel_record_counts(session)

    assert after_counts == before_counts, (
        f"{label} changed forbidden outbound/channel table counts"
    )
    return response


async def _dispatch_side_effect_counts(session) -> dict[str, int]:
    models = {
        "dispatches": AutopilotDispatch,
        "cap_buckets": AutopilotDispatchCapBucket,
        "cap_reservations": AutopilotDispatchCapReservation,
        "conversations": Conversation,
        "messages": Message,
        "delivery_events": EmailDeliveryEvent,
    }
    return {
        name: int(
            (await session.execute(select(func.count(model.id)))).scalar_one()
        )
        for name, model in models.items()
    }


def test_one_combined_approval_is_required_before_executor_side_effects(
    monkeypatch,
):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_plan_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            after_plan_counts = await _channel_record_counts(session)
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()
            run = await session.get(AutopilotOutreachRun, plan.run_id)
            before_dispatch = await _dispatch_side_effect_counts(session)

        assert after_plan_counts == before_plan_counts
        assert len(gates) == 1
        assert gates[0].id == plan.approval_gate_id
        assert gates[0].status == GateStatus.APPROVED
        assert len(digests) == 1
        assert digests[0].approval_gate_id == plan.approval_gate_id
        assert run is not None
        assert run.status == "staged"
        assert run.approval_gate_id == plan.approval_gate_id

        monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "true")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
        execute_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert execute_response.status_code == 200, execute_response.text
        execute_payload = execute_response.json()
        assert execute_payload["status"] == "sent"
        assert execute_payload["transport"] == "stub"
        assert execute_payload["network_delivery"] is False
        assert execute_payload["external_provider_called"] is False
        assert execute_payload["dispatch_count"] == 1
        assert execute_payload["replayed_count"] == 0

        async with session_factory() as session:
            after_dispatch = await _dispatch_side_effect_counts(session)
        assert after_dispatch == {
            "dispatches": before_dispatch["dispatches"] + 1,
            "cap_buckets": before_dispatch["cap_buckets"] + 3,
            "cap_reservations": before_dispatch["cap_reservations"] + 3,
            "conversations": before_dispatch["conversations"] + 1,
            "messages": before_dispatch["messages"] + 1,
            "delivery_events": before_dispatch["delivery_events"] + 1,
        }

        replay_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert replay_response.status_code == 200, replay_response.text
        assert replay_response.json()["replayed_count"] == 1
        assert replay_response.json()["new_dispatch_count"] == 0
        assert replay_response.json()["outreach_triggered"] is False
        async with session_factory() as session:
            assert await _dispatch_side_effect_counts(session) == after_dispatch

    asyncio.run(_run_with_db(monkeypatch, _seed_verified_pilot_context, scenario))


def test_unpaid_plan_preparation_fails_closed_without_outbound_side_effects(
    monkeypatch,
):
    async def scenario(session_factory):
        client = _client()
        activation = client.post(
            "/api/vehicle-requests/1/request-autopilot",
            headers=_buyer_headers(1),
        )
        assert activation.status_code == 200

        response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="unpaid outreach plan",
            operation=lambda: client.get(
                "/api/vehicle-requests/1/autopilot-outreach-plan",
                headers=_buyer_headers(1),
            ),
        )
        assert response.json()["plan_status"] == "not_ready"
        assert response.json()["outreach_run_id"] is None
        assert response.json()["approval_gate_id"] is None
        assert response.json()["dispatch_count"] == 0
        assert response.json()["external_provider_called"] is False

        async with session_factory() as session:
            runs = (
                await session.execute(select(AutopilotOutreachRun))
            ).scalars().all()
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            assert runs == []
            assert gates == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_combined_plan_rejection_has_zero_forbidden_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        rejected = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="reject combined outreach plan",
            operation=lambda: client.post(
                "/api/vehicle-requests/1/autopilot-outreach-plan/reject",
                headers=_buyer_headers(1),
            ),
        )
        assert rejected.json()["plan_status"] == "rejected"
        assert rejected.json()["dispatch_count"] == 0
        assert rejected.json()["external_provider_called"] is False

        async with session_factory() as session:
            gate = await session.get(ApprovalGate, plan.approval_gate_id)
            digests = (
                await session.execute(select(AutopilotApprovalDigest))
            ).scalars().all()
            dispatches = (
                await session.execute(select(AutopilotDispatch))
            ).scalars().all()
        assert gate is not None
        assert gate.status == GateStatus.REJECTED
        assert digests == []
        assert dispatches == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_cancel_auto_built_run_has_zero_forbidden_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)

        cancelled = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="cancel auto-built run",
            operation=lambda: client.post(
                f"/api/admin/autopilot-outreach-runs/{plan.run_id}/cancel",
                headers=_admin_headers(),
                json={"cancel_reason": "Buyer asked operator to stop."},
            ),
        )
        assert cancelled.json()["run"]["status"] == "cancelled"
        assert cancelled.json()["result"]["side_effect_counts"]["all_zero"] is True

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_retired_and_unimplemented_outbound_routes_are_not_exposed(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        paths = [
            f"/api/admin/autopilot-activations/{plan.activation_id}/prepare-kickoff-draft",
            f"/api/admin/autopilot-activations/{plan.activation_id}/run-final-preflight",
            f"/api/admin/autopilot-activations/{plan.activation_id}/stage-outreach-run",
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/dealer-target-set/build",
            f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/request-buyer-review",
            f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/target-envelopes/prepare",
            f"/api/admin/autopilot-target-envelope-sets/{plan.envelope_set_id}/request-buyer-review",
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/send",
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/launch",
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/start-outreach",
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/execute",
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/deliver",
        ]
        for path in paths:
            response = await _assert_no_forbidden_outbound_delta(
                session_factory,
                label=f"retired route {path}",
                operation=lambda path=path: client.post(
                    path,
                    headers=_admin_headers(),
                ),
                expected_status=404,
            )
            assert response.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_kill_switch_blocks_send_before_transport(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            before_dispatch = await _dispatch_side_effect_counts(session)

        monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "true")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "true")
        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "autopilot_global_kill_switch_enabled"
        async with session_factory() as session:
            assert await _dispatch_side_effect_counts(session) == before_dispatch

    asyncio.run(_run_with_db(monkeypatch, _seed_verified_pilot_context, scenario))


def test_internal_canary_requires_allowlisted_recipient(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            before_dispatch = await _dispatch_side_effect_counts(session)

        # Canary mode on with an empty target allowlist blocks every send.
        monkeypatch.setenv("OTDZEN_AUTOPILOT_EXECUTION_PROVIDER", "sendgrid")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "true")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON", "[]")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "false")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_EMAIL_LIVE", "true")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_STATES", "TX")
        monkeypatch.setenv("OTDZEN_AUTOPILOT_ALLOWED_CHANNELS", "email")
        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert response.status_code == 409, response.text
        async with session_factory() as session:
            assert await _dispatch_side_effect_counts(session) == before_dispatch

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
