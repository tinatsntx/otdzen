import asyncio

import pytest
from sqlalchemy import select

import services.api.main as api_main
from packages.core.enums import GateStatus, GateType
from packages.db.models import ApprovalGate, AuditEvent, AutopilotOutreachRun, ProductEvent
from packages.schemas.core import PolicyEvalResponse
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_final_preflight import _prepare_approved_activation
from test_autopilot_outreach_staging import _run_preflight
from services.api.security import reset_rate_limit_store


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _stage_run(client) -> tuple[int, int]:
    activation_id, _gate_id = _prepare_approved_activation(client)
    preflight = _run_preflight(client, activation_id)
    assert preflight["status"] == "passed"
    response = client.post(
        f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
        headers=_admin_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["run"]["status"] == "staged"
    return activation_id, payload["run"]["id"]


def test_cancel_outreach_run_records_cancelled_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, run_id = _stage_run(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/cancel",
            headers=_admin_headers(),
            json={"cancel_reason": "Operator cancelled before live outreach review."},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["activation"]["id"] == activation_id
        assert payload["run"]["status"] == "cancelled"
        assert payload["run"]["cancelled_at"] is not None
        assert payload["run"]["cancel_reason"] == "Operator cancelled before live outreach review."
        assert payload["result"]["status"] == "cancelled"
        assert payload["result"]["side_effect_counts"]["all_zero"] is True
        assert payload["activation"]["kickoff_plan_json"]["staged_outreach_run"]["status"] == "cancelled"
        assert payload["activation"]["kickoff_plan_json"]["outreach_triggered"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            run = await session.get(AutopilotOutreachRun, run_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert run.status == "cancelled"
            assert run.cancel_reason == "Operator cancelled before live outreach review."
            assert run.side_effect_counts_json["all_zero"] is True
            assert "autopilot_outreach_run_cancelled" in [event.event_name for event in product_events]
            assert "autopilot.outreach_run_cancelled" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_expire_outreach_run_records_expired_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_run(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["run"]["status"] == "expired"
        assert payload["run"]["expires_at"] is not None
        assert payload["result"]["status"] == "expired"
        assert payload["result"]["side_effect_counts"]["all_zero"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            run = await session.get(AutopilotOutreachRun, run_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert run.status == "expired"
            assert run.expires_at is not None
            assert "autopilot_outreach_run_expired" in [event.event_name for event in product_events]
            assert "autopilot.outreach_run_expired" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_revalidate_staged_run_passes_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_run(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["run"]["status"] == "staged"
        assert payload["result"]["status"] == "passed"
        assert payload["result"]["checks"]["buyer_authorization_approved"] is True
        assert payload["result"]["checks"]["policy_allows_stored_draft"] is True
        assert payload["result"]["checks"]["forbidden_side_effects_zero"] is True
        assert payload["result"]["side_effect_counts"]["all_zero"] is True
        revalidation = payload["run"]["dealer_channel_plan_json"]["last_revalidation"]
        assert revalidation["result_status"] == "passed"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_outreach_run_revalidated" in [event.event_name for event in product_events]
            assert "autopilot.outreach_run_revalidated" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_revalidate_blocks_when_policy_blocks_without_side_effects(monkeypatch):
    async def blocked_policy(*_args, **_kwargs):
        return PolicyEvalResponse(
            allowed=False,
            requires_buyer_approval=True,
            gate_required="unsupported_savings_claim",
            reason="Policy revalidation block",
            severity="block",
            matched_terms=["best deal"],
            blocked_terms=["best deal"],
            reasons=["unsupported_savings_claim"],
        )

    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_run(client)
        monkeypatch.setattr(api_main.policy_service, "evaluate_outbound_message", blocked_policy)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["run"]["status"] == "blocked"
        assert payload["result"]["status"] == "blocked"
        assert "Policy revalidation block" in payload["result"]["blocked_reasons"]
        assert payload["result"]["policy_decision"]["allowed"] is False
        assert payload["result"]["side_effect_counts"]["all_zero"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            run = await session.get(AutopilotOutreachRun, run_id)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert run.status == "blocked"
            assert "autopilot_outreach_run_revalidation_blocked" in [event.event_name for event in product_events]
            assert "autopilot.outreach_run_revalidation_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_revalidate_blocks_on_new_pending_gate_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_run(client)

        async with session_factory() as session:
            session.add(
                ApprovalGate(
                    buyer_id=1,
                    vehicle_request_id=1,
                    gate_type=GateType.CONTRACT,
                    summary="New contract approval is pending.",
                    metadata_json={"kind": "test_pending_contract_gate"},
                    status=GateStatus.PENDING,
                )
            )
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["run"]["status"] == "blocked"
        assert payload["result"]["status"] == "blocked"
        assert payload["result"]["checks"]["no_pending_blocking_approval_gates_except_authorization"] is False
        assert payload["result"]["checks"]["no_newer_blocking_approval_gates"] is False
        assert "Pending approval gates remain before outreach can be considered." in payload["result"]["blocked_reasons"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_lifecycle_endpoints_are_operator_protected_and_status_guarded(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        _activation_id, run_id = _stage_run(client)

        buyer_cancel = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/cancel",
            headers=_buyer_headers(1),
            json={"cancel_reason": "not allowed"},
        )
        buyer_expire = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
            headers=_buyer_headers(1),
        )
        buyer_revalidate = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
            headers=_buyer_headers(1),
        )
        missing = client.post(
            "/api/admin/autopilot-outreach-runs/999/revalidate",
            headers=_admin_headers(),
        )

        assert buyer_cancel.status_code == 403
        assert buyer_expire.status_code == 403
        assert buyer_revalidate.status_code == 403
        assert missing.status_code == 404

        expired = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
            headers=_admin_headers(),
        )
        revalidate_expired = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
            headers=_admin_headers(),
        )
        cancel_expired = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/cancel",
            headers=_admin_headers(),
            json={"cancel_reason": "too late"},
        )

        assert expired.status_code == 200
        assert revalidate_expired.status_code == 400
        assert cancel_expired.status_code == 400

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
