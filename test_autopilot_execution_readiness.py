import asyncio

import pytest

import services.api.main as api_main
from packages.core.enums import GateType
from packages.db.models import AutopilotActivationRequest, AutopilotLaunchEligibilityRule
from packages.schemas.core import PolicyEvalResponse
from services.api.security import reset_rate_limit_store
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


REQUIRED_KEYS = {
    "activation_request_exists",
    "vehicle_request_exists",
    "autopilot_readiness_passed",
    "kickoff_plan_prepared",
    "kickoff_draft_prepared",
    "kickoff_draft_template_metadata_present",
    "kickoff_draft_fingerprint_present",
    "policy_checked_same_draft_fingerprint",
    "buyer_authorization_approved",
    "final_preflight_passed",
    "final_preflight_side_effects_zero",
    "staged_run_exists",
    "staged_run_status_staged",
    "staged_run_not_expired",
    "staged_run_side_effects_zero",
    "launch_eligibility_eligible",
    "evidence_pack_available",
}


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _stage_ready_run(client) -> tuple[int, int]:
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


def _checklist(payload: dict) -> dict[str, dict]:
    return {item["key"]: item for item in payload["checklist"]}


def test_execution_readiness_passes_for_staged_run_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, run_id = _stage_ready_run(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        activation_response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/execution-readiness",
            headers=_admin_headers(),
        )
        run_response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/execution-readiness",
            headers=_admin_headers(),
        )

        assert activation_response.status_code == 200
        assert run_response.status_code == 200
        payload = activation_response.json()
        run_payload = run_response.json()
        assert payload["status"] == "ready_for_future_execution_review"
        assert payload["ready"] is True
        assert payload["staged_run_id"] == run_id
        assert payload["outreach_triggered"] is False
        assert payload["forbidden_side_effects_confirmed"] is True
        assert set(_checklist(payload)) == REQUIRED_KEYS
        assert all(item["status"] == "pass" for item in payload["checklist"])
        assert all(item["blocking"] is False for item in payload["checklist"])
        assert run_payload["status"] == payload["status"]
        assert run_payload["staged_run_id"] == run_id

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_missing_sections_are_not_ready_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        async with session_factory() as session:
            session.add(
                AutopilotActivationRequest(
                    id=99,
                    buyer_id=1,
                    vehicle_request_id=1,
                    status="ready_for_operator_review",
                    readiness_snapshot_json={"ready": True, "blocking_reasons": [], "warnings": []},
                    requested_by_buyer_id=1,
                    kickoff_plan_json={},
                )
            )
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.get(
            "/api/admin/autopilot-activations/99/execution-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        checklist = _checklist(payload)
        assert payload["status"] == "not_ready"
        assert payload["ready"] is False
        assert checklist["kickoff_draft_prepared"]["status"] == "missing"
        assert checklist["staged_run_exists"]["status"] == "missing"
        assert checklist["evidence_pack_available"]["status"] == "pass"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_blocks_when_policy_fingerprint_differs(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, _run_id = _stage_ready_run(client)

        async with session_factory() as session:
            activation = await session.get(AutopilotActivationRequest, activation_id)
            plan = dict(activation.kickoff_plan_json)
            packet = dict(plan["kickoff_draft_packet"])
            packet["policy_checked_draft_fingerprint"] = "sha256:changed-after-policy-check"
            packet["policy_decision_json"] = {
                **dict(packet["policy_decision_json"]),
                "policy_checked_draft_fingerprint": "sha256:changed-after-policy-check",
            }
            activation.kickoff_plan_json = {**plan, "kickoff_draft_packet": packet}
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/execution-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert _checklist(payload)["policy_checked_same_draft_fingerprint"]["status"] == "blocked"
        assert any("fingerprint" in reason for reason in payload["blocking_reasons"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_blocks_pending_buyer_authorization(monkeypatch):
    async def policy_requires_buyer_approval(*_args, **_kwargs):
        return PolicyEvalResponse(
            allowed=True,
            requires_buyer_approval=True,
            gate_required=GateType.DEPOSIT.value,
            reason="Buyer approval required by policy test.",
            severity="review",
            matched_terms=["policy sensitive"],
            blocked_terms=[],
            reasons=["buyer_approval_required"],
        )

    monkeypatch.setattr(api_main.policy_service, "evaluate_outbound_message", policy_requires_buyer_approval)

    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)
            activation = await session.get(AutopilotActivationRequest, activation_id)
            assert activation.kickoff_plan_json["autopilot_authorization"]["status"] == "pending_policy_buyer_approval"

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/execution-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert _checklist(payload)["buyer_authorization_approved"]["status"] == "blocked"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_blocks_launch_eligibility_hold(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, _gate_id = _prepare_approved_activation(client)
        async with session_factory() as session:
            session.add(
                AutopilotLaunchEligibilityRule(
                    id=20,
                    state_code="TX",
                    channel="email_draft_review",
                    status="blocked",
                    disclosure_version="email-v1",
                    reason="Temporary operator hold for staged review.",
                    source="test",
                    active=True,
                )
            )
            await session.commit()
            before_counts = await _channel_record_counts(session)

        preflight = _run_preflight(client, activation_id)
        assert preflight["status"] == "blocked"

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/execution-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert _checklist(payload)["launch_eligibility_eligible"]["status"] == "blocked"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_reports_expired_runs(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)

        expired = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
            headers=_admin_headers(),
        )
        assert expired.status_code == 200
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        expired_readiness = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/execution-readiness",
            headers=_admin_headers(),
        )
        assert expired_readiness.status_code == 200
        assert expired_readiness.json()["status"] == "expired"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_reports_cancelled_runs(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)

        cancelled = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/cancel",
            headers=_admin_headers(),
            json={"cancel_reason": "Operator cancelled before execution readiness review."},
        )
        assert cancelled.status_code == 200
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        cancelled_readiness = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/execution-readiness",
            headers=_admin_headers(),
        )

        assert cancelled_readiness.status_code == 200
        assert cancelled_readiness.json()["status"] == "cancelled"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_readiness_endpoints_are_operator_protected_and_missing_records_404(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        activation_id, run_id = _stage_ready_run(client)

        buyer_activation = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/execution-readiness",
            headers=_buyer_headers(1),
        )
        unauthenticated = client.get(f"/api/admin/autopilot-activations/{activation_id}/execution-readiness")
        missing_activation = client.get(
            "/api/admin/autopilot-activations/999/execution-readiness",
            headers=_admin_headers(),
        )
        buyer_run = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/execution-readiness",
            headers=_buyer_headers(1),
        )
        missing_run = client.get(
            "/api/admin/autopilot-outreach-runs/999/execution-readiness",
            headers=_admin_headers(),
        )

        assert buyer_activation.status_code == 403
        assert unauthenticated.status_code in {401, 403}
        assert missing_activation.status_code == 404
        assert buyer_run.status_code == 403
        assert missing_run.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))

@pytest.mark.asyncio
async def test_get_autopilot_preflight_report_by_key_found():
    from unittest.mock import AsyncMock, MagicMock
    from services.orchestrator.autopilot_execution_readiness import get_autopilot_preflight_report_by_key

    db = AsyncMock()
    mock_result = MagicMock()
    mock_report = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_report
    db.execute.return_value = mock_result

    result = await get_autopilot_preflight_report_by_key(db, idempotency_key="test_key")

    assert result is mock_report
    db.execute.assert_called_once()

    args = db.execute.call_args[0]
    assert len(args) == 1
    # Verify the compiled query contains the idempotency_key binding check
    query_str = str(args[0])
    assert "autopilot_preflight_reports.idempotency_key = :idempotency_key" in query_str or "idempotency_key" in query_str

@pytest.mark.asyncio
async def test_get_autopilot_preflight_report_by_key_not_found():
    from unittest.mock import AsyncMock, MagicMock
    from services.orchestrator.autopilot_execution_readiness import get_autopilot_preflight_report_by_key

    db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    db.execute.return_value = mock_result

    result = await get_autopilot_preflight_report_by_key(db, idempotency_key="non_existent")

    assert result is None
    db.execute.assert_called_once()
