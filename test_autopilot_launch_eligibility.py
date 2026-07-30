import asyncio
from collections import Counter
from datetime import timedelta

from sqlalchemy import select

from packages.core.time import utc_now
from packages.core.us_states import US_STATE_CODES
from packages.db.models import (
    AuditEvent,
    AutopilotLaunchEligibilityRule,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    ProductEvent,
    VehicleRequest,
)
from seed_db import seed_autopilot_launch_eligibility_rules
from services.policy.launch_eligibility import (
    AUTOPILOT_LIVE_DISCLOSURE_VERSION,
    evaluate_autopilot_launch_eligibility,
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


async def _seed_ready_context_with_live_eligibility(session) -> None:
    await _seed_ready_context(session)
    await seed_autopilot_launch_eligibility_rules(session)


def test_seeded_live_eligibility_covers_every_supported_state_and_channel(monkeypatch):
    async def scenario(session_factory):
        async with session_factory() as session:
            rules = (
                await session.execute(
                    select(AutopilotLaunchEligibilityRule).where(
                        AutopilotLaunchEligibilityRule.active.is_(True),
                        AutopilotLaunchEligibilityRule.status == "eligible",
                        AutopilotLaunchEligibilityRule.channel.in_(("email", "webform")),
                        AutopilotLaunchEligibilityRule.disclosure_version
                        == AUTOPILOT_LIVE_DISCLOSURE_VERSION,
                    )
                )
            ).scalars().all()

            combinations = Counter((rule.state_code, rule.channel) for rule in rules)
            expected = {
                (state_code, channel)
                for state_code in US_STATE_CODES
                for channel in ("email", "webform")
            }
            assert set(combinations) == expected
            assert all(count == 1 for count in combinations.values())

    asyncio.run(
        _run_with_db(
            monkeypatch,
            _seed_ready_context_with_live_eligibility,
            scenario,
        )
    )


def test_launch_eligibility_evaluator_handles_rules_and_edge_cases(monkeypatch):
    async def scenario(session_factory):
        async with session_factory() as session:
            eligible = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="tx",
                channel="email-draft-review",
                disclosure_version="email-v1",
            )
            assert eligible.status == "eligible"
            assert eligible.allowed is True
            assert eligible.matched_rule_id == 1

            email_eligible = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="TX",
                channel="email",
                disclosure_version=AUTOPILOT_LIVE_DISCLOSURE_VERSION,
            )
            assert email_eligible.status == "eligible"
            assert email_eligible.allowed is True

            webform_eligible = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="TX",
                channel="webform",
                disclosure_version=AUTOPILOT_LIVE_DISCLOSURE_VERSION,
            )
            assert webform_eligible.status == "eligible"
            assert webform_eligible.allowed is True

            missing_rule = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="CA",
                channel="email_draft_review",
                disclosure_version="email-v1",
            )
            assert missing_rule.status == "unknown"
            assert missing_rule.allowed is False

            malformed_state = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="Texas",
                channel="email_draft_review",
                disclosure_version="email-v1",
            )
            assert malformed_state.status == "unknown"

            missing_disclosure = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="TX",
                channel="email_draft_review",
                disclosure_version=None,
            )
            assert missing_disclosure.status == "unknown"

            unknown_channel = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="TX",
                channel="fax_machine",
                disclosure_version="email-v1",
            )
            assert unknown_channel.status == "unknown"
            assert unknown_channel.channel is None

            session.add_all(
                [
                    AutopilotLaunchEligibilityRule(
                        id=1000,
                        state_code="CA",
                        channel="email_draft_review",
                        status="eligible",
                        disclosure_version="email-v1",
                        reason="Inactive rule should not match.",
                        source="test",
                        active=False,
                    ),
                    AutopilotLaunchEligibilityRule(
                        id=1001,
                        state_code="OK",
                        channel="email_draft_review",
                        status="eligible",
                        disclosure_version="email-v1",
                        reason="Expired rule should not match.",
                        source="test",
                        active=True,
                        effective_from=utc_now() - timedelta(days=2),
                        effective_to=utc_now() - timedelta(days=1),
                    ),
                    AutopilotLaunchEligibilityRule(
                        id=1002,
                        state_code="TX",
                        channel="email_draft_review",
                        status="blocked",
                        disclosure_version="email-v1",
                        reason="Newer rule blocks staged review for regression coverage.",
                        source="test",
                        active=True,
                    ),
                ]
            )
            await session.commit()

            inactive_rule = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="CA",
                channel="email_draft_review",
                disclosure_version="email-v1",
            )
            assert inactive_rule.status == "unknown"

            expired_rule = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="OK",
                channel="email_draft_review",
                disclosure_version="email-v1",
            )
            assert expired_rule.status == "unknown"

            ambiguous = await evaluate_autopilot_launch_eligibility(
                session,
                state_code="TX",
                channel="email_draft_review",
                disclosure_version="email-v1",
            )
            assert ambiguous.status == "unknown"
            assert ambiguous.allowed is False
            assert ambiguous.matched_rule_id is None
            assert ambiguous.matched_rule_count == 2
            assert "fails closed" in ambiguous.reason

    asyncio.run(
        _run_with_db(
            monkeypatch,
            _seed_ready_context_with_live_eligibility,
            scenario,
        )
    )


def test_operator_can_list_and_evaluate_launch_eligibility(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        buyer_blocked = client.get("/api/admin/autopilot-launch-eligibility", headers=_buyer_headers(1))
        unauthenticated = client.get("/api/admin/autopilot-launch-eligibility")
        assert buyer_blocked.status_code == 403
        assert unauthenticated.status_code in {401, 403}

        listed = client.get("/api/admin/autopilot-launch-eligibility", headers=_admin_headers())
        assert listed.status_code == 200
        assert any(rule["channel"] == "email_draft_review" for rule in listed.json())

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        evaluated = client.post(
            "/api/admin/autopilot-launch-eligibility/evaluate",
            headers=_admin_headers(),
            json={"vehicle_request_id": 1},
        )
        assert evaluated.status_code == 200
        payload = evaluated.json()
        assert payload["status"] == "eligible"
        assert payload["allowed"] is True
        assert payload["state_code"] == "TX"
        assert payload["channel"] == "email_draft_review"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_launch_eligibility_evaluated" in [event.event_name for event in product_events]
            assert "autopilot.launch_eligibility_evaluated" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_paid_plan_revalidation_includes_launch_eligibility_check_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/revalidate",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        report = response.json()["result"]
        assert report["status"] == "passed"
        assert report["checks"]["launch_eligibility_allowed"] is True
        assert report["launch_eligibility"]["status"] == "eligible"
        assert report["launch_eligibility"]["channel"] == "email_draft_review"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            run = await session.get(AutopilotOutreachRun, plan.run_id)
            preflight = await session.get(
                AutopilotPreflightReport,
                run.preflight_report_id,
            )
            assert after_counts == before_counts
            assert preflight.status == "passed"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_paid_plan_revalidation_blocks_unknown_launch_eligibility_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)
        async with session_factory() as session:
            vehicle_request = await session.get(VehicleRequest, 1)
            vehicle_request.purchase_state = "CA"
            await session.commit()
            before_counts = await _channel_record_counts(session)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{plan.run_id}/revalidate",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        report = response.json()["result"]
        assert report["status"] == "blocked"
        assert report["checks"]["launch_eligibility_allowed"] is False
        assert report["launch_eligibility"]["status"] == "unknown"
        assert any("Launch eligibility" in reason for reason in report["blocked_reasons"])

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_launch_eligibility_blocked" in [event.event_name for event in product_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_revalidation_blocks_when_launch_eligibility_changes_without_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        plan = _prepare_paid_outreach_plan(client, approve=True)
        run_id = plan.run_id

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

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["result"]["status"] == "blocked"
        assert payload["result"]["checks"]["launch_eligibility_allowed"] is False
        assert payload["result"]["launch_eligibility"]["status"] == "unknown"
        assert (
            payload["result"]["launch_eligibility"]["matched_rule_count"] == 2
        )
        assert payload["result"]["side_effect_counts"]["all_zero"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            run = await session.get(AutopilotOutreachRun, run_id)
            assert after_counts == before_counts
            assert run.status == "blocked"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
