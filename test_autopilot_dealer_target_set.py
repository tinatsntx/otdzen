from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import (
    AuditEvent,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    ProductEvent,
)
from services.api.security import reset_rate_limit_store
from services.orchestrator.autopilot_targeting import (
    get_autopilot_dealer_target_set_by_key,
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


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _stage_ready_run(client) -> tuple[int, int]:
    """Legacy helper returning the run auto-built by the paid plan."""
    plan = _prepare_paid_outreach_plan(client, approve=True)
    return plan.activation_id, plan.run_id


def test_paid_plan_auto_builds_target_set_idempotently(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        plan = _prepare_paid_outreach_plan(client, approve=False)
        duplicate = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert duplicate.status_code == 200
        assert duplicate.json()["target_set_id"] == plan.target_set_id

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            target_sets = (
                await session.execute(select(AutopilotDealerTargetSet))
            ).scalars().all()
            targets = (
                await session.execute(select(AutopilotDealerTarget))
            ).scalars().all()
            product_events = (
                await session.execute(
                    select(ProductEvent).where(
                        ProductEvent.event_name
                        == "autopilot_dealer_target_set_built"
                    )
                )
            ).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(
                        AuditEvent.event_type
                        == "autopilot.dealer_target_set_built"
                    )
                )
            ).scalars().all()

        assert after_counts == before_counts
        assert len(target_sets) == 1
        assert len(targets) == 1
        assert target_sets[0].id == plan.target_set_id
        assert target_sets[0].status == "ready"
        assert target_sets[0].included_target_count == 1
        assert targets[0].status == "included"
        assert targets[0].channel == "email_draft_review"
        assert targets[0].launch_eligibility_status == "eligible"
        assert len(product_events) == 1
        assert len(audit_events) == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_manual_stage_and_target_build_routes_are_retired(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        stage = client.post(
            f"/api/admin/autopilot-activations/{plan.activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )
        build = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )
        combined = client.get(
            "/api/vehicle-requests/1/autopilot-outreach-plan",
            headers=_buyer_headers(1),
        )

        assert stage.status_code == 404
        assert build.status_code == 404
        assert combined.status_code == 200
        assert combined.json()["target_set_id"] == plan.target_set_id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_auto_built_target_set_keeps_contacts_redacted(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        async with session_factory() as session:
            target = (
                await session.execute(
                    select(AutopilotDealerTarget).where(
                        AutopilotDealerTarget.target_set_id
                        == plan.target_set_id
                    )
                )
            ).scalar_one()

        assert (
            target.contact_evidence_summary_json["raw_contact_value_included"]
            is False
        )
        assert "sales@austintoyota.example" not in str(
            target.contact_evidence_summary_json
        )

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_get_autopilot_dealer_target_set_by_key(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=False)

        async with session_factory() as session:
            target_set = await session.get(
                AutopilotDealerTargetSet,
                plan.target_set_id,
            )
            fetched = await get_autopilot_dealer_target_set_by_key(
                session,
                idempotency_key=target_set.idempotency_key,
            )

        assert fetched is not None
        assert fetched.id == plan.target_set_id

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
