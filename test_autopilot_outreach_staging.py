from __future__ import annotations

import asyncio

from sqlalchemy import select

from packages.core.enums import GateStatus
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    ProductEvent,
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


def test_paid_plan_auto_stages_one_monitorable_run_without_side_effects(
    monkeypatch,
):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=False)
        duplicate = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )
        listed = client.get(
            f"/api/admin/autopilot-outreach-runs?activation_id={plan.activation_id}",
            headers=_admin_headers(),
        )
        detail = client.get(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}",
            headers=_admin_headers(),
        )

        assert duplicate.status_code == 200
        assert duplicate.json()["outreach_run_id"] == plan.run_id
        assert duplicate.json()["approval_gate_id"] == plan.approval_gate_id
        assert duplicate.json()["plan_status"] == "pending_approval"
        assert listed.status_code == 200
        assert [run["id"] for run in listed.json()] == [plan.run_id]
        assert detail.status_code == 200
        run_payload = detail.json()
        assert run_payload["status"] == "staged"
        assert run_payload["approval_gate_id"] == plan.approval_gate_id
        assert run_payload["preflight_snapshot_json"]["status"] == "passed"
        assert run_payload["forbidden_side_effects_confirmed"] is True
        assert run_payload["side_effect_counts_json"]["all_zero"] is True
        assert run_payload["dealer_channel_plan_json"]["execution_enabled"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            runs = (
                await session.execute(select(AutopilotOutreachRun))
            ).scalars().all()
            preflights = (
                await session.execute(select(AutopilotPreflightReport))
            ).scalars().all()
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            activation = await session.get(
                AutopilotActivationRequest,
                plan.activation_id,
            )
            product_events = (
                await session.execute(select(ProductEvent))
            ).scalars().all()
            audit_events = (
                await session.execute(select(AuditEvent))
            ).scalars().all()

        assert after_counts == before_counts
        assert len(runs) == 1
        assert runs[0].id == plan.run_id
        assert runs[0].status == "staged"
        assert runs[0].idempotency_key.startswith(
            "autopilot-outreach-plan-v1:run:"
        )
        assert len(preflights) == 1
        assert preflights[0].status == "passed"
        assert preflights[0].side_effect_counts_json["all_zero"] is True
        assert len(gates) == 1
        assert gates[0].id == plan.approval_gate_id
        assert gates[0].status == GateStatus.PENDING
        assert activation is not None
        assert activation.reviewed_by_operator_id is None
        assert [
            event.event_name
            for event in product_events
            if event.event_name == "autopilot_outreach_plan_prepared"
        ] == ["autopilot_outreach_plan_prepared"]
        assert [
            event.event_type
            for event in audit_events
            if event.event_type == "autopilot.outreach_plan_prepared"
        ] == ["autopilot.outreach_plan_prepared"]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_retired_manual_prepare_preflight_stage_and_review_routes_remain_404(
    monkeypatch,
):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        retired_requests = [
            (
                "post",
                f"/api/admin/autopilot-activations/{plan.activation_id}/prepare-kickoff-plan",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-activations/{plan.activation_id}/prepare-kickoff-draft",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-activations/{plan.activation_id}/request-buyer-authorization",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-activations/{plan.activation_id}/run-final-preflight",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-activations/{plan.activation_id}/stage-outreach-run",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-outreach-runs/{plan.run_id}/dealer-target-set/build",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/request-buyer-review",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-dealer-target-sets/{plan.target_set_id}/target-envelopes/prepare",
                _admin_headers(),
            ),
            (
                "post",
                f"/api/admin/autopilot-target-envelope-sets/{plan.envelope_set_id}/request-buyer-review",
                _admin_headers(),
            ),
            (
                "get",
                "/api/vehicle-requests/1/autopilot-authorization",
                _buyer_headers(1),
            ),
            (
                "post",
                "/api/vehicle-requests/1/autopilot-authorization/approve",
                _buyer_headers(1),
            ),
            (
                "get",
                "/api/vehicle-requests/1/autopilot-target-set-review",
                _buyer_headers(1),
            ),
            (
                "post",
                "/api/vehicle-requests/1/autopilot-target-set-review/approve",
                _buyer_headers(1),
            ),
            (
                "get",
                "/api/vehicle-requests/1/autopilot-target-envelope-review",
                _buyer_headers(1),
            ),
            (
                "post",
                "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
                _buyer_headers(1),
            ),
        ]
        for method, path, headers in retired_requests:
            response = getattr(client, method)(path, headers=headers)
            assert response.status_code == 404, f"{method.upper()} {path}"

        current = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )
        assert current.status_code == 200
        assert current.json()["outreach_run_id"] == plan.run_id
        assert current.json()["approval_gate_id"] == plan.approval_gate_id

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            runs = (
                await session.execute(select(AutopilotOutreachRun))
            ).scalars().all()
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
        assert after_counts == before_counts
        assert [run.id for run in runs] == [plan.run_id]
        assert [gate.id for gate in gates] == [plan.approval_gate_id]
        assert gates[0].status == GateStatus.PENDING

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_operator_monitor_surfaces_are_protected_and_missing_runs_are_404(
    monkeypatch,
):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        blocked_list = client.get(
            "/api/admin/autopilot-outreach-runs",
            headers=_buyer_headers(1),
        )
        blocked_detail = client.get(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}",
            headers=_buyer_headers(1),
        )
        missing = client.get(
            "/api/admin/autopilot-outreach-runs/999",
            headers=_admin_headers(),
        )

        assert blocked_list.status_code == 403
        assert blocked_detail.status_code == 403
        assert missing.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
