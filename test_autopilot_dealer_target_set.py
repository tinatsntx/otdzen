import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import (
    AuditEvent,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotLaunchEligibilityRule,
    Dealer,
    ProductEvent,
    Quote,
)
from packages.core.enums import QuoteStatus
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
from services.orchestrator.autopilot_targeting import (
    get_autopilot_dealer_target_set_by_key,
)
from test_autopilot_outreach_staging import _run_preflight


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


def test_dealer_target_set_builds_idempotently_without_outbound_side_effects(
    monkeypatch,
):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        first = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )
        second = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        payload = first.json()
        duplicate = second.json()
        assert duplicate["id"] == payload["id"]
        assert payload["status"] == "ready"
        assert payload["target_count"] == 1
        assert payload["included_target_count"] == 1
        assert payload["forbidden_side_effects_confirmed"] is True
        assert payload["side_effect_counts_json"]["all_zero"] is True
        target = payload["targets"][0]
        assert target["status"] == "included"
        assert target["channel"] == "email_draft_review"
        assert target["launch_eligibility_status"] == "eligible"
        assert (
            target["contact_evidence_summary_json"]["raw_contact_value_included"]
            is False
        )
        assert "sales@austintoyota.example" not in str(target)

        by_run = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set",
            headers=_admin_headers(),
        )
        by_set = client.get(
            f"/api/admin/autopilot-dealer-target-sets/{payload['id']}",
            headers=_admin_headers(),
        )
        assert by_run.status_code == 200
        assert by_set.status_code == 200
        assert by_run.json()["id"] == payload["id"]
        assert by_set.json()["id"] == payload["id"]

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            target_sets = (
                (await session.execute(select(AutopilotDealerTargetSet)))
                .scalars()
                .all()
            )
            targets = (
                (await session.execute(select(AutopilotDealerTarget))).scalars().all()
            )
            product_events = (
                (
                    await session.execute(
                        select(ProductEvent).where(
                            ProductEvent.event_name
                            == "autopilot_dealer_target_set_built"
                        )
                    )
                )
                .scalars()
                .all()
            )
            audit_events = (
                (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type == "autopilot.dealer_target_set_built"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert after_counts == before_counts
            assert len(target_sets) == 1
            assert len(targets) == 1
            assert len(product_events) == 1
            assert len(audit_events) == 1
            assert (
                product_events[0].properties_json["outbound_records_created"] is False
            )

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_dealer_target_set_marks_missing_contact_context_without_discovery(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)
        async with session_factory() as session:
            dealer = await session.get(Dealer, 1)
            dealer.contact_email = None
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "missing_context"
        assert payload["missing_context_target_count"] == 1
        assert payload["targets"][0]["status"] == "missing_context"
        assert (
            "no discovery was started"
            in " ".join(payload["targets"][0]["blocking_reasons_json"]).lower()
        )

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_dealer_target_set_excludes_internal_dealers(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)
        async with session_factory() as session:
            session.add(
                Dealer(
                    id=3,
                    rooftop_name="OTDZEN Demo Toyota",
                    group_name="Internal Test Group",
                    state="TX",
                    city="Austin",
                    franchise_brand="Toyota",
                    primary_domain="otdzen.invalid",
                    contact_email="internal@otdzen.invalid",
                    response_score=1.0,
                    active=True,
                )
            )
            session.add(
                Quote(
                    id=30,
                    buyer_id=1,
                    vehicle_request_id=1,
                    dealer_id=3,
                    source_type="upload",
                    vehicle_price=39900,
                    dealer_discount=3000,
                    manufacturer_incentives=0,
                    clean_selling_price=39900,
                    conditional_rebates_total=0,
                    dealer_addons_total=0,
                    doc_fee=225,
                    tax=2400,
                    registration=125,
                    other_fees_total=0,
                    out_the_door_total=42650,
                    clean_out_the_door_total=42650,
                    comparable_score=0.95,
                    parse_confidence=0.94,
                    status=QuoteStatus.VERIFIED,
                )
            )
            await session.commit()

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["target_count"] == 1
        assert payload["targets"][0]["dealer_name"] == "Austin Toyota"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_dealer_target_set_filters_quote_dealers_outside_request_radius(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)
        async with session_factory() as session:
            session.add(
                Dealer(
                    id=4,
                    rooftop_name="Houston Toyota",
                    group_name="Houston Auto Group",
                    state="TX",
                    city="Houston",
                    franchise_brand="Toyota",
                    primary_domain="houstontoyota.example",
                    contact_email="sales@houstontoyota.example",
                    response_score=0.99,
                    active=True,
                )
            )
            session.add(
                Quote(
                    id=40,
                    buyer_id=1,
                    vehicle_request_id=1,
                    dealer_id=4,
                    source_type="upload",
                    vehicle_price=39900,
                    dealer_discount=3000,
                    manufacturer_incentives=0,
                    clean_selling_price=39900,
                    conditional_rebates_total=0,
                    dealer_addons_total=0,
                    doc_fee=225,
                    tax=2400,
                    registration=125,
                    other_fees_total=0,
                    out_the_door_total=42650,
                    clean_out_the_door_total=42650,
                    comparable_score=0.95,
                    parse_confidence=0.94,
                    status=QuoteStatus.VERIFIED,
                )
            )
            await session.commit()

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["target_count"] == 1
        assert [target["dealer_name"] for target in payload["targets"]] == [
            "Austin Toyota"
        ]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_dealer_target_set_blocks_target_when_launch_eligibility_changes(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)
        async with session_factory() as session:
            session.add(
                AutopilotLaunchEligibilityRule(
                    id=30,
                    state_code="TX",
                    channel="email_draft_review",
                    status="blocked",
                    disclosure_version="email-v1",
                    reason="Temporary target-set hold.",
                    source="test",
                    active=True,
                )
            )
            await session.commit()

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "blocked"
        assert payload["blocked_target_count"] == 1
        assert payload["targets"][0]["status"] == "blocked"
        assert payload["targets"][0]["launch_eligibility_status"] == "blocked"

        async with session_factory() as session:
            product_events = (
                (
                    await session.execute(
                        select(ProductEvent).where(
                            ProductEvent.event_name
                            == "autopilot_dealer_target_set_blocked"
                        )
                    )
                )
                .scalars()
                .all()
            )
            audit_events = (
                (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type
                            == "autopilot.dealer_target_set_blocked"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(product_events) == 1
            assert len(audit_events) == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_dealer_target_set_requires_operator_and_ready_staged_run(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        _activation_id, run_id = _stage_ready_run(client)

        buyer_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_buyer_headers(1),
        )
        unauthenticated = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build"
        )
        missing = client.post(
            "/api/admin/autopilot-outreach-runs/999/dealer-target-set/build",
            headers=_admin_headers(),
        )
        expired = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
            headers=_admin_headers(),
        )
        expired_build = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )

        assert buyer_response.status_code == 403
        assert unauthenticated.status_code in {401, 403}
        assert missing.status_code == 404
        assert expired.status_code == 200
        assert expired_build.status_code == 400

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_get_autopilot_dealer_target_set_by_key(monkeypatch):
    async def scenario(session_factory):
        async with session_factory() as session:
            target_set = AutopilotDealerTargetSet(
                buyer_id=1,
                vehicle_request_id=1,
                activation_request_id=1,
                outreach_run_id=1,
                status="ready",
                idempotency_key="test_idempotency_key_123",
                source="test",
                strategy_version="1.0",
                target_count=1,
                included_target_count=1,
                blocked_target_count=0,
                review_required_target_count=0,
                missing_context_target_count=0,
                side_effect_counts_json={},
                forbidden_side_effects_confirmed=True,
                created_by_operator_id=None,
            )
            session.add(target_set)
            await session.commit()

            result = await get_autopilot_dealer_target_set_by_key(
                session, idempotency_key="test_idempotency_key_123"
            )
            assert result is not None
            assert result.idempotency_key == "test_idempotency_key_123"

            missing_result = await get_autopilot_dealer_target_set_by_key(
                session, idempotency_key="missing_key"
            )
            assert missing_result is None

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
