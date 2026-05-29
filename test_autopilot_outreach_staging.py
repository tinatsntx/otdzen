import asyncio

from sqlalchemy import select

import services.api.main as api_main
from packages.db.models import (
    AuditEvent,
    AutopilotOutreachRun,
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
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_final_preflight import _prepare_approved_activation


def _run_preflight(client, activation_id: int):
    response = client.post(
        f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
        headers=_admin_headers(),
    )
    assert response.status_code == 200
    return response.json()["report"]


def test_stage_outreach_run_creates_idempotent_staged_record_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, gate_id = _prepare_approved_activation(client)
        preflight_report = _run_preflight(client, activation_id)
        assert preflight_report["status"] == "passed"

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )
        duplicate = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )

        assert first.status_code == 200
        assert duplicate.status_code == 200
        first_payload = first.json()
        duplicate_payload = duplicate.json()
        run = first_payload["run"]
        assert run["id"] == duplicate_payload["run"]["id"]
        assert run["status"] == "staged"
        assert run["approval_gate_id"] == gate_id
        assert run["preflight_report_id"] == preflight_report["id"]
        assert run["recommended_first_channel"] == "email_draft_review"
        assert run["forbidden_side_effects_confirmed"] is True
        assert run["side_effect_counts_json"]["all_zero"] is True
        assert all(value == 0 for value in run["side_effect_counts_json"]["delta"].values())
        assert run["dealer_channel_plan_json"]["execution_enabled"] is False
        assert "body_text" not in run["kickoff_draft_snapshot_json"]
        assert run["kickoff_draft_snapshot_json"]["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert run["kickoff_draft_snapshot_json"]["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert run["kickoff_draft_snapshot_json"]["draft_fingerprint"].startswith("sha256:")
        assert (
            run["kickoff_draft_snapshot_json"]["policy_checked_draft_fingerprint"]
            == run["kickoff_draft_snapshot_json"]["draft_fingerprint"]
        )
        assert first_payload["activation"]["kickoff_plan_json"]["staged_outreach_run"]["status"] == "staged"
        assert first_payload["activation"]["kickoff_plan_json"]["outreach_triggered"] is False

        listed = client.get(
            f"/api/admin/autopilot-outreach-runs?activation_id={activation_id}",
            headers=_admin_headers(),
        )
        detail = client.get(f"/api/admin/autopilot-outreach-runs/{run['id']}", headers=_admin_headers())
        assert listed.status_code == 200
        assert listed.json()[0]["id"] == run["id"]
        assert detail.status_code == 200
        assert detail.json()["id"] == run["id"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            runs = (await session.execute(select(AutopilotOutreachRun))).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            staged_product_events = [
                event for event in product_events if event.event_name == "autopilot_outreach_run_staged"
            ]
            assert after_counts == before_counts
            assert len(runs) == 1
            assert len(staged_product_events) == 1
            assert staged_product_events[0].properties_json["outbound_records_created"] is False
            assert "autopilot.outreach_run_staged" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_stage_outreach_run_is_operator_protected_and_missing_activation_404(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        activation_id, _gate_id = _prepare_approved_activation(client)
        _run_preflight(client, activation_id)

        blocked = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_buyer_headers(1),
        )
        missing = client.post(
            "/api/admin/autopilot-activations/999/stage-outreach-run",
            headers=_admin_headers(),
        )
        list_blocked = client.get("/api/admin/autopilot-outreach-runs", headers=_buyer_headers(1))
        detail_blocked = client.get("/api/admin/autopilot-outreach-runs/1", headers=_buyer_headers(1))

        assert blocked.status_code == 403
        assert missing.status_code == 404
        assert list_blocked.status_code == 403
        assert detail_blocked.status_code == 403

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_stage_outreach_run_requires_passed_preflight(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, _gate_id = _prepare_approved_activation(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )

        assert response.status_code == 400
        assert "Passed final preflight" in response.json()["detail"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            runs = (await session.execute(select(AutopilotOutreachRun))).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert runs == []
            assert "autopilot_outreach_run_blocked" in [event.event_name for event in product_events]
            assert "autopilot.outreach_run_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_stage_outreach_run_records_blocked_run_for_non_passed_preflight(monkeypatch):
    async def blocked_policy(*_args, **_kwargs):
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
        preflight_report = _run_preflight(client, activation_id)
        assert preflight_report["status"] == "policy_blocked"

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200
        run = response.json()["run"]
        assert run["status"] == "blocked"
        assert run["preflight_report_id"] == preflight_report["id"]
        assert run["forbidden_side_effects_confirmed"] is True
        assert run["side_effect_counts_json"]["all_zero"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_outreach_run_blocked" in [event.event_name for event in product_events]
            assert "autopilot.outreach_run_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
