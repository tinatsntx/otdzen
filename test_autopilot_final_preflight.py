import asyncio

from sqlalchemy import select

import services.api.main as api_main
from packages.db.models import (
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotPreflightReport,
    ProductEvent,
)
from packages.schemas.core import PolicyEvalResponse
from services.messaging.template_registry import AUTOPILOT_KICKOFF_TEMPLATE_ID, AUTOPILOT_KICKOFF_TEMPLATE_VERSION
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts, _prepare_draft_and_authorization


def _prepare_approved_activation(client) -> tuple[int, int]:
    activation_id, gate_id = _prepare_draft_and_authorization(client)
    approved = client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(1))
    assert approved.status_code == 200
    assert approved.json()["authorization_status"] == "approved_no_outreach_started"
    return activation_id, gate_id


def test_final_preflight_passes_after_buyer_authorization_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, gate_id = _prepare_approved_activation(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        payload = response.json()
        report = payload["report"]
        assert report["status"] == "passed"
        assert report["approval_gate_id"] == gate_id
        assert report["forbidden_side_effects_confirmed"] is True
        assert all(value is True for value in report["readiness_snapshot_json"]["checks"].values())
        assert report["side_effect_counts_json"]["all_zero"] is True
        assert all(value == 0 for value in report["side_effect_counts_json"]["delta"].values())
        assert report["kickoff_draft_snapshot_json"]["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert report["kickoff_draft_snapshot_json"]["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert report["kickoff_draft_snapshot_json"]["draft_fingerprint"].startswith("sha256:")
        assert report["policy_decision_json"]["policy_checked_template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert report["policy_decision_json"]["policy_checked_template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert (
            report["policy_decision_json"]["policy_checked_draft_fingerprint"]
            == report["kickoff_draft_snapshot_json"]["draft_fingerprint"]
        )
        assert payload["activation"]["kickoff_plan_json"]["final_preflight_report"]["status"] == "passed"
        assert payload["activation"]["kickoff_plan_json"]["outreach_triggered"] is False

        listed = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/preflight-reports",
            headers=_admin_headers(),
        )
        assert listed.status_code == 200
        assert listed.json()[0]["status"] == "passed"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            preflight_reports = (await session.execute(select(AutopilotPreflightReport))).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert len(preflight_reports) == 1
            assert "autopilot_final_preflight_passed" in [event.event_name for event in product_events]
            assert "autopilot.final_preflight_passed" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_preflight_is_operator_protected_and_missing_activation_404(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        activation_id, _gate_id = _prepare_approved_activation(client)

        blocked = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_buyer_headers(1),
        )
        missing = client.post(
            "/api/admin/autopilot-activations/999/run-final-preflight",
            headers=_admin_headers(),
        )
        list_blocked = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/preflight-reports",
            headers=_buyer_headers(1),
        )

        assert blocked.status_code == 403
        assert missing.status_code == 404
        assert list_blocked.status_code == 403

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_preflight_requires_buyer_authorization(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, _gate_id = _prepare_draft_and_authorization(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        report = response.json()["report"]
        assert report["status"] == "authorization_required"
        assert report["readiness_snapshot_json"]["checks"]["buyer_authorization_approved"] is False
        assert "Autopilot outreach authorization is not satisfied." in report["blocked_reasons_json"]
        assert report["forbidden_side_effects_confirmed"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_final_preflight_blocked" in [event.event_name for event in product_events]
            assert "autopilot.final_preflight_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_preflight_records_policy_block_without_side_effects(monkeypatch):
    policy_called = False

    async def blocked_policy(*_args, **_kwargs):
        nonlocal policy_called
        policy_called = True
        return PolicyEvalResponse(
            allowed=False,
            requires_buyer_approval=False,
            gate_required="unsupported_savings_claim",
            reason="Policy test block",
            severity="block",
            matched_terms=["best deal"],
            blocked_terms=["best deal"],
            reasons=["unsupported_savings_claim"],
        )

    async def scenario(session_factory):
        client = _client()
        activation_id, _gate_id = _prepare_approved_activation(client)
        monkeypatch.setattr(api_main.policy_service, "evaluate_outbound_message", blocked_policy)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        report = response.json()["report"]
        assert policy_called is True
        assert report["status"] == "policy_blocked"
        assert report["policy_decision_json"]["allowed"] is False
        assert report["readiness_snapshot_json"]["checks"]["policy_allows_draft"] is False
        assert "Policy test block" in report["blocked_reasons_json"]
        assert report["forbidden_side_effects_confirmed"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_preflight_missing_context_when_draft_is_absent(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            activation = await session.get(AutopilotActivationRequest, activation_id)
            activation.kickoff_plan_json = {}
            activation.status = "requested"
            await session.commit()

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        report = response.json()["report"]
        assert report["status"] == "missing_context"
        assert report["readiness_snapshot_json"]["checks"]["kickoff_draft_exists"] is False
        assert "Kickoff draft packet is missing." in report["blocked_reasons_json"]
        assert report["forbidden_side_effects_confirmed"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_final_preflight_missing_context" in [event.event_name for event in product_events]
            assert "autopilot.final_preflight_missing_context" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
