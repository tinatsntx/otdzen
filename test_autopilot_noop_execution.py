import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import (
    AuditEvent,
    AutopilotNoopExecutionItem,
    AutopilotNoopExecutionReport,
    AutopilotTargetEnvelope,
    ProductEvent,
)
from services.api.security import reset_rate_limit_store
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_authorization import _prepare_paid_outreach_plan
from test_autopilot_target_envelope_review import _prepare_envelope_set


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _prepare_final_ready_context(client) -> tuple[int, int, int, int]:
    plan = _prepare_paid_outreach_plan(client, approve=True)
    revalidation = client.post(
        f"/api/admin/autopilot-outreach-runs/{plan.run_id}/revalidate",
        headers=_admin_headers(),
    )
    assert revalidation.status_code == 200, revalidation.text
    assert revalidation.json()["result"]["status"] == "passed"
    return (
        plan.activation_id,
        plan.run_id,
        plan.target_set_id,
        plan.envelope_set_id,
    )


def test_noop_execution_rehearsal_blocks_idempotently_without_legacy_launch_evidence(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )
        listed = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert listed.status_code == 200, listed.text
        payload = first.json()
        assert second.json()["id"] == payload["id"]
        assert listed.json()["id"] == payload["id"]
        assert payload["status"] == "blocked"
        assert payload["adapter_name"] == "noop"
        assert payload["envelope_set_id"] == envelope_set_id
        assert payload["target_count"] > 0
        assert payload["simulated_success_count"] == 0
        assert payload["simulated_blocked_count"] == payload["target_count"]
        assert payload["simulated_missing_context_count"] == 0
        assert payload["forbidden_side_effects_confirmed"] is True
        assert payload["side_effect_counts_json"]["all_zero"] is True
        assert all(item["status"] == "simulated_blocked" for item in payload["items"])
        assert all(
            "Launch eligibility is missing or not eligible."
            in item["blocking_reasons_json"]
            for item in payload["items"]
        )
        assert all(item["simulated_provider_result_json"]["adapter"] == "noop" for item in payload["items"])
        assert all(item["simulated_provider_result_json"]["external_provider_called"] is False for item in payload["items"])
        assert all(item["simulated_provider_result_json"]["outbound_record_created"] is False for item in payload["items"])

        detail = client.get(
            f"/api/admin/autopilot-noop-execution-reports/{payload['id']}",
            headers=_admin_headers(),
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["id"] == payload["id"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            reports = (await session.execute(select(AutopilotNoopExecutionReport))).scalars().all()
            items = (await session.execute(select(AutopilotNoopExecutionItem))).scalars().all()
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

        assert after_counts == before_counts
        assert len(reports) == 1
        assert len(items) == payload["target_count"]
        assert [event.event_name for event in product_events].count("autopilot_noop_execution_blocked") == 1
        assert [event.event_type for event in audit_events].count("autopilot.noop_execution_blocked") == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_noop_execution_requires_operator_and_existing_run(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)

        buyer = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_buyer_headers(1),
        )
        unauthenticated = client.post(f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run")
        missing = client.post(
            "/api/admin/autopilot-outreach-runs/999/noop-execution/run",
            headers=_admin_headers(),
        )
        missing_get = client.get(
            "/api/admin/autopilot-noop-execution-reports/999",
            headers=_admin_headers(),
        )

        assert buyer.status_code == 403
        assert unauthenticated.status_code == 403
        assert missing.status_code == 404
        assert missing_get.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_noop_execution_blocks_when_final_readiness_is_not_ready(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_envelope_set(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["simulated_success_count"] == 0
        assert payload["simulated_blocked_count"] == payload["target_count"]
        assert any(
            "Launch eligibility is missing or not eligible." in reason
            for item in payload["items"]
            for reason in item["blocking_reasons_json"]
        )
        assert payload["side_effect_counts_json"]["all_zero"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

        assert after_counts == before_counts
        assert "autopilot_noop_execution_blocked" in [event.event_name for event in product_events]
        assert "autopilot.noop_execution_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_noop_execution_does_not_reach_provider_when_legacy_readiness_is_missing(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            envelope = (
                await session.execute(
                    select(AutopilotTargetEnvelope).where(AutopilotTargetEnvelope.envelope_set_id == envelope_set_id).limit(1)
                )
            ).scalar_one()
            envelope.body_preview = "I am a human negotiator and can accept the final purchase order for you."
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["simulated_blocked_count"] == 1
        item = payload["items"][0]
        assert item["status"] == "simulated_blocked"
        assert item["policy_decision_json"]["allowed"] is True
        assert "Launch eligibility is missing or not eligible." in item["blocking_reasons_json"]
        assert item["simulated_provider_result_json"]["external_provider_called"] is False
        assert item["simulated_provider_result_json"]["outbound_record_created"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)

        assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))

def test_autopilot_noop_execution_idempotency_key(monkeypatch):
    from services.orchestrator.autopilot_noop_execution import autopilot_noop_execution_idempotency_key

    class MockRun:
        id = 1
        status = "staged"
        activation_request_id = 10
        vehicle_request_id = 100

    class MockEnvelopeSet:
        id = 2
        status = "ready"

    class MockEnvelope:
        def __init__(self, id, template_id, draft_fingerprint):
            self.id = id
            self.status = "simulated_ready"
            self.template_id = template_id
            self.template_version = "v1"
            self.draft_fingerprint = draft_fingerprint
            self.launch_eligibility_status = "eligible"
            self.policy_decision_json = {"allowed": True}

    run = MockRun()
    envelope_set = MockEnvelopeSet()

    final_readiness = {
        "status": "ready",
        "ready": True,
        "checklist": [
            {
                "key": "test_key",
                "status": "passed",
                "blocking": False,
                "source_entity_type": "some_type",
                "source_entity_id": 123
            }
        ]
    }

    env1 = MockEnvelope(1001, "tmp_1", "abc")
    envelopes = [env1]

    key1 = autopilot_noop_execution_idempotency_key(
        run=run,
        envelope_set=envelope_set,
        final_readiness=final_readiness,
        envelopes=envelopes
    )

    key2 = autopilot_noop_execution_idempotency_key(
        run=run,
        envelope_set=envelope_set,
        final_readiness=final_readiness,
        envelopes=envelopes
    )

    assert key1 == key2
    assert key1.startswith(f"autopilot-noop-execution:{run.id}:{envelope_set.id}:")

    env2 = MockEnvelope(1001, "tmp_2", "abc") # changed template_id

    key3 = autopilot_noop_execution_idempotency_key(
        run=run,
        envelope_set=envelope_set,
        final_readiness=final_readiness,
        envelopes=[env2]
    )

    assert key1 != key3
