import asyncio
from collections.abc import Callable

import pytest
from sqlalchemy import func, select

from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationPayment,
    AutopilotDispatch,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
    Conversation,
    EmailDeliveryEvent,
    Message,
)
from services.billing.autopilot_activation import (
    AUTOPILOT_BETA_POLICY_VERSION,
    DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS,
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


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


async def _assert_no_forbidden_outbound_delta(
    session_factory,
    *,
    label: str,
    operation: Callable[[], object],
    expected_status: int = 200,
):
    async with session_factory() as session:
        before_counts = await _channel_record_counts(session)

    response = operation()
    assert response.status_code == expected_status, f"{label} returned {response.status_code}: {response.text}"

    async with session_factory() as session:
        after_counts = await _channel_record_counts(session)

    assert after_counts == before_counts, f"{label} changed forbidden outbound/channel table counts"
    return response


async def _dispatch_side_effect_counts(session) -> dict[str, int]:
    models = {
        "dispatches": AutopilotDispatch,
        "cap_buckets": AutopilotDispatchCapBucket,
        "cap_reservations": AutopilotDispatchCapReservation,
        "conversations": Conversation,
        "messages": Message,
        "delivery_events": EmailDeliveryEvent,
    }
    return {
        name: int(
            (
                await session.execute(select(func.count(model.id)))
            ).scalar_one()
        )
        for name, model in models.items()
    }


def test_autopilot_sends_only_after_every_safety_invariant_holds(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        activation_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="request Autopilot",
            operation=lambda: client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1)),
        )
        activation_id = activation_response.json()["activation"]["id"]

        await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="prepare kickoff plan",
            operation=lambda: client.post(
                f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-plan",
                headers=_admin_headers(),
            ),
        )

        draft_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="prepare kickoff draft",
            operation=lambda: client.post(
                f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
                headers=_admin_headers(),
            ),
        )
        assert draft_response.json()["kickoff_plan_json"]["kickoff_draft_packet"]["draft_status"] == "prepared"

        authorization_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="request buyer authorization",
            operation=lambda: client.post(
                f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
                headers=_admin_headers(),
            ),
        )
        assert authorization_response.json()["kickoff_plan_json"]["autopilot_authorization"]["status"] == "pending_buyer_authorization"

        approved_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="buyer approve authorization",
            operation=lambda: client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(1)),
        )
        assert approved_response.json()["authorization_status"] == "approved_no_outreach_started"

        preflight_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="run final preflight",
            operation=lambda: client.post(
                f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
                headers=_admin_headers(),
            ),
        )
        assert preflight_response.json()["report"]["status"] == "passed"
        assert preflight_response.json()["report"]["side_effect_counts_json"]["all_zero"] is True

        stage_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="stage outreach run",
            operation=lambda: client.post(
                f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
                headers=_admin_headers(),
            ),
        )
        run_id = stage_response.json()["run"]["id"]
        assert stage_response.json()["run"]["status"] == "staged"
        assert stage_response.json()["run"]["side_effect_counts_json"]["all_zero"] is True

        target_set_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="build dealer target set",
            operation=lambda: client.post(
                f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
                headers=_admin_headers(),
            ),
        )
        target_set_id = target_set_response.json()["id"]
        assert target_set_response.json()["forbidden_side_effects_confirmed"] is True

        review_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="request buyer target-set review",
            operation=lambda: client.post(
                f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
                headers=_admin_headers(),
            ),
        )
        assert review_response.json()["buyer_review_status"] == "pending_buyer"

        target_set_approve_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="buyer approve target-set review",
            operation=lambda: client.post(
                "/api/vehicle-requests/1/autopilot-target-set-review/approve",
                headers=_buyer_headers(1),
            ),
        )
        assert target_set_approve_response.json()["review_status"] == "approved"

        envelope_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="prepare target envelope previews",
            operation=lambda: client.post(
                f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
                headers=_admin_headers(),
            ),
        )
        assert envelope_response.json()["status"] == "prepared"
        assert envelope_response.json()["side_effect_counts_json"]["all_zero"] is True
        envelope_set_id = envelope_response.json()["id"]

        envelope_review_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="request buyer target-envelope review",
            operation=lambda: client.post(
                f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
                headers=_admin_headers(),
            ),
        )
        assert envelope_review_response.json()["buyer_review_status"] == "pending_buyer"

        envelope_approve_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="buyer approve target-envelope review",
            operation=lambda: client.post(
                "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
                headers=_buyer_headers(1),
            ),
        )
        assert envelope_approve_response.json()["review_status"] == "approved"

        final_readiness_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="final outreach readiness",
            operation=lambda: client.get(
                f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
                headers=_admin_headers(),
            ),
        )
        assert final_readiness_response.json()["status"] == "ready_for_future_execution_review"
        assert final_readiness_response.json()["side_effect_counts"]["all_zero"] is True

        noop_execution_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="no-op execution rehearsal",
            operation=lambda: client.post(
                f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
                headers=_admin_headers(),
            ),
        )
        assert noop_execution_response.json()["status"] == "completed"
        assert noop_execution_response.json()["adapter_name"] == "noop"
        assert noop_execution_response.json()["side_effect_counts_json"]["all_zero"] is True
        assert noop_execution_response.json()["forbidden_side_effects_confirmed"] is True

        async with session_factory() as session:
            payment = (
                await session.execute(
                    select(AutopilotActivationPayment).where(
                        AutopilotActivationPayment.activation_request_id
                        == activation_id
                    )
                )
            ).scalar_one_or_none()
            if payment is None:
                payment = AutopilotActivationPayment(
                    buyer_id=1,
                    vehicle_request_id=1,
                    activation_request_id=activation_id,
                    provider="stripe",
                    status="paid",
                    mode="mock",
                    amount_cents=DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS,
                    currency="usd",
                    beta_policy_version=AUTOPILOT_BETA_POLICY_VERSION,
                    idempotency_key=f"guardrail-paid:{activation_id}",
                    paid_at=utc_now(),
                )
                session.add(payment)
            else:
                payment.provider = "stripe"
                payment.status = "paid"
                payment.mode = "mock"
                payment.amount_cents = DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS
                payment.currency = "usd"
                payment.beta_policy_version = AUTOPILOT_BETA_POLICY_VERSION
                payment.paid_at = utc_now()
                payment.refunded_at = None
                payment.credit_issued_at = None
            await session.commit()
            before_dispatch = await _dispatch_side_effect_counts(session)

        monkeypatch.setenv(
            "OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED",
            "true",
        )
        monkeypatch.setenv(
            "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH",
            "false",
        )
        execute_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )

        assert execute_response.status_code == 200, execute_response.text
        execute_payload = execute_response.json()
        assert execute_payload["status"] == "sent"
        assert execute_payload["transport"] == "stub"
        assert execute_payload["network_delivery"] is False
        assert execute_payload["external_provider_called"] is False
        assert execute_payload["dispatch_count"] == 1
        assert execute_payload["replayed_count"] == 0

        async with session_factory() as session:
            after_dispatch = await _dispatch_side_effect_counts(session)
        assert after_dispatch == {
            "dispatches": before_dispatch["dispatches"] + 1,
            "cap_buckets": before_dispatch["cap_buckets"] + 3,
            "cap_reservations": before_dispatch["cap_reservations"] + 3,
            "conversations": before_dispatch["conversations"] + 1,
            "messages": before_dispatch["messages"] + 1,
            "delivery_events": before_dispatch["delivery_events"] + 1,
        }

        replay_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
            headers=_admin_headers(),
        )
        assert replay_response.status_code == 200, replay_response.text
        assert replay_response.json()["replayed_count"] == 1
        assert replay_response.json()["new_dispatch_count"] == 0
        assert replay_response.json()["outreach_triggered"] is False
        async with session_factory() as session:
            assert await _dispatch_side_effect_counts(session) == after_dispatch

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_expire_staged_run_has_zero_forbidden_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        activation_id = activation_response.json()["activation"]["id"]
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(1)).status_code == 200
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        ).status_code == 200
        stage_response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )
        assert stage_response.status_code == 200
        run_id = stage_response.json()["run"]["id"]

        expire_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="expire staged run",
            operation=lambda: client.post(
                f"/api/admin/autopilot-outreach-runs/{run_id}/expire",
                headers=_admin_headers(),
            ),
        )
        assert expire_response.json()["run"]["status"] == "expired"
        assert expire_response.json()["result"]["side_effect_counts"]["all_zero"] is True

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_reject_target_set_review_has_zero_forbidden_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        activation_id = activation_response.json()["activation"]["id"]
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(1)).status_code == 200
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        ).status_code == 200
        stage_response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )
        assert stage_response.status_code == 200
        run_id = stage_response.json()["run"]["id"]
        target_set_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )
        assert target_set_response.status_code == 200
        target_set_id = target_set_response.json()["id"]
        review_response = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        )
        assert review_response.status_code == 200

        reject_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="buyer reject target-set review",
            operation=lambda: client.post(
                "/api/vehicle-requests/1/autopilot-target-set-review/reject",
                headers=_buyer_headers(1),
            ),
        )
        assert reject_response.json()["review_status"] == "rejected"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_reject_target_envelope_review_has_zero_forbidden_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        activation_id = activation_response.json()["activation"]["id"]
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post("/api/vehicle-requests/1/autopilot-authorization/approve", headers=_buyer_headers(1)).status_code == 200
        assert client.post(
            f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
            headers=_admin_headers(),
        ).status_code == 200
        stage_response = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
            headers=_admin_headers(),
        )
        assert stage_response.status_code == 200
        run_id = stage_response.json()["run"]["id"]
        target_set_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
            headers=_admin_headers(),
        )
        assert target_set_response.status_code == 200
        target_set_id = target_set_response.json()["id"]
        assert client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
            headers=_admin_headers(),
        ).status_code == 200
        assert client.post(
            "/api/vehicle-requests/1/autopilot-target-set-review/approve",
            headers=_buyer_headers(1),
        ).status_code == 200
        envelope_response = client.post(
            f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
            headers=_admin_headers(),
        )
        assert envelope_response.status_code == 200
        envelope_set_id = envelope_response.json()["id"]
        assert client.post(
            f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
            headers=_admin_headers(),
        ).status_code == 200

        reject_response = await _assert_no_forbidden_outbound_delta(
            session_factory,
            label="buyer reject target-envelope review",
            operation=lambda: client.post(
                "/api/vehicle-requests/1/autopilot-target-envelope-review/reject",
                headers=_buyer_headers(1),
            ),
        )
        assert reject_response.json()["review_status"] == "rejected"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_unimplemented_live_execution_like_autopilot_routes_are_not_exposed(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        live_execution_paths = [
            "/api/admin/autopilot-outreach-runs/1/send",
            "/api/admin/autopilot-outreach-runs/1/launch",
            "/api/admin/autopilot-outreach-runs/1/start-outreach",
            "/api/admin/autopilot-outreach-runs/1/execute",
            "/api/admin/autopilot-outreach-runs/1/deliver",
        ]
        for path in live_execution_paths:
            response = client.post(path, headers=_admin_headers())
            assert response.status_code == 404, path

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
