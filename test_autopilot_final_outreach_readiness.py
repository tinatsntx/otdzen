import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import AutopilotOutreachRun, AutopilotTargetEnvelope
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
from test_autopilot_target_envelope_review import _prepare_envelope_set


REQUIRED_FINAL_KEYS = {
    "outreach_run_exists",
    "outreach_run_status_staged",
    "activation_request_exists",
    "vehicle_request_exists",
    "kickoff_draft_prepared",
    "kickoff_draft_template_metadata_present",
    "kickoff_draft_fingerprint_present",
    "policy_checked_same_draft_fingerprint",
    "buyer_outreach_authorization_approved",
    "final_preflight_passed",
    "final_preflight_side_effects_zero",
    "launch_eligibility_eligible",
    "dealer_target_set_exists",
    "dealer_target_set_ready_or_reviewable",
    "buyer_target_set_review_approved",
    "target_envelope_set_exists",
    "target_envelope_set_prepared",
    "target_envelope_policy_checks_passed_or_recorded",
    "buyer_target_envelope_review_approved",
    "evidence_pack_available",
    "no_outbound_side_effects_zero",
}


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _checklist(payload: dict) -> dict[str, dict]:
    return {item["key"]: item for item in payload["checklist"]}


def _prepare_final_ready_context(client) -> tuple[int, int, int, int]:
    activation_id, run_id, target_set_id, envelope_set_id = _prepare_envelope_set(client)
    review = client.post(
        f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
        headers=_admin_headers(),
    )
    assert review.status_code == 200, review.text
    approve = client.post(
        "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
        headers=_buyer_headers(1),
    )
    assert approve.status_code == 200, approve.text
    return activation_id, run_id, target_set_id, envelope_set_id


def test_final_outreach_readiness_passes_after_all_buyer_reviews_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, target_set_id, envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        checklist = _checklist(payload)
        assert payload["status"] == "ready_for_future_execution_review"
        assert payload["ready"] is True
        assert payload["outreach_triggered"] is False
        assert payload["forbidden_side_effects_confirmed"] is True
        assert payload["side_effect_counts"]["all_zero"] is True
        assert set(checklist) == REQUIRED_FINAL_KEYS
        assert all(item["status"] == "pass" for item in payload["checklist"])
        assert payload["summary"]["target_set_id"] == target_set_id
        assert payload["summary"]["target_envelope_set_id"] == envelope_set_id
        assert payload["summary"]["buyer_target_set_review_status"] == "approved"
        assert payload["summary"]["buyer_target_envelope_review_status"] == "approved"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_outreach_readiness_blocks_missing_target_set_review(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id = _build_target_set(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        checklist = _checklist(payload)
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert checklist["buyer_target_set_review_approved"]["status"] == "blocked"
        assert checklist["target_envelope_set_exists"]["status"] == "missing"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_outreach_readiness_blocks_missing_envelope_review(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_envelope_set(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        checklist = _checklist(payload)
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert checklist["target_envelope_set_prepared"]["status"] == "pass"
        assert checklist["buyer_target_envelope_review_approved"]["status"] == "blocked"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_outreach_readiness_blocks_launch_eligibility_regression(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            run = await session.get(AutopilotOutreachRun, run_id)
            run.dealer_channel_plan_json = {
                **dict(run.dealer_channel_plan_json or {}),
                "launch_eligibility": {
                    "allowed": False,
                    "status": "blocked",
                    "reason": "Regression hold before final readiness.",
                },
            }
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert _checklist(payload)["launch_eligibility_eligible"]["status"] == "blocked"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


@pytest.mark.parametrize("regression", ["policy_blocked", "fingerprint_changed"])
def test_final_outreach_readiness_blocks_stale_or_disallowed_envelope_policy(
    monkeypatch, regression
):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, envelope_set_id = (
            _prepare_final_ready_context(client)
        )
        async with session_factory() as session:
            result = await session.execute(
                select(AutopilotTargetEnvelope).where(
                    AutopilotTargetEnvelope.envelope_set_id == envelope_set_id
                )
            )
            envelope = result.scalars().first()
            assert envelope is not None
            if regression == "policy_blocked":
                envelope.policy_decision_json = {
                    **dict(envelope.policy_decision_json or {}),
                    "allowed": False,
                }
            else:
                envelope.draft_fingerprint = "changed-after-policy-check"
            await session.commit()

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["ready"] is False
        assert (
            _checklist(payload)[
                "target_envelope_policy_checks_passed_or_recorded"
            ]["status"]
            == "blocked"
        )

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_outreach_readiness_reports_expired_run(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)

        expired = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
            headers=_admin_headers(),
        )
        assert expired.status_code == 200, expired.text
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        expired_response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )
        assert expired_response.status_code == 200
        assert expired_response.json()["status"] == "expired"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_outreach_readiness_reports_cancelled_run(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)

        cancelled = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/cancel",
            headers=_admin_headers(),
            json={"cancel_reason": "Regression test cancellation before final readiness."},
        )
        assert cancelled.status_code == 200, cancelled.text
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        cancelled_response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_admin_headers(),
        )
        assert cancelled_response.status_code == 200
        assert cancelled_response.json()["status"] == "cancelled"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_final_outreach_readiness_endpoint_is_operator_protected(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)

        buyer = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
            headers=_buyer_headers(1),
        )
        unauthenticated = client.get(f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness")
        missing = client.get(
            "/api/admin/autopilot-outreach-runs/999/final-outreach-readiness",
            headers=_admin_headers(),
        )

        assert buyer.status_code == 403
        assert unauthenticated.status_code in {401, 403}
        assert missing.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
