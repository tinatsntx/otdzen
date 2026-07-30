from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from packages.core.time import utc_now
from packages.db.models import (
    AuditEvent,
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    Buyer,
    ProductEvent,
    Purchase,
)
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)


async def _seed_comp_context(session, *, internal_buyer: bool) -> None:
    await _seed_ready_context(session)
    buyer = await session.get(Buyer, 1)
    assert buyer is not None
    if internal_buyer:
        buyer.email = "qa-canary@otdzen.com"
        buyer.legal_name = "OTDZEN QA Buyer"
    else:
        buyer.legal_name = "OTDZEN QA Buyer"
    activation = AutopilotActivationRequest(
        id=1,
        buyer_id=buyer.id,
        vehicle_request_id=1,
        status="kickoff_plan_prepared",
        readiness_snapshot_json={"ready": True},
        kickoff_plan_json={"internal_canary": True},
    )
    session.add(activation)
    await session.flush()
    session.add(
        AutopilotActivationPayment(
            buyer_id=buyer.id,
            vehicle_request_id=1,
            activation_request_id=activation.id,
            provider="stripe",
            status="not_started",
            mode="disabled",
            amount_cents=9900,
            currency="usd",
            beta_policy_version="founding-autopilot-beta-v1",
            idempotency_key="autopilot-payment-before-comp",
            provider_payload_summary_json={},
            status_history_json=[],
            metadata_json={
                "processed_event_ids": [],
                "required_for_live_outreach": True,
            },
        )
    )


def _operator_headers() -> dict[str, str]:
    headers = _admin_headers()
    headers["x-otdzen-operator-role"] = "operator"
    return headers


def test_internal_comp_activation_is_admin_only(monkeypatch) -> None:
    async def seed(session) -> None:
        await _seed_comp_context(session, internal_buyer=True)

    async def scenario(session_factory) -> None:
        client = _client()
        path = "/api/admin/autopilot-activations/1/internal-comp"

        assert client.post(path, headers=_buyer_headers(1), json={}).status_code == 403
        assert client.post(path, headers=_operator_headers(), json={}).status_code == 403

        async with session_factory() as session:
            payment = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalar_one()
            assert payment.provider == "stripe"
            assert payment.status == "not_started"
            assert (
                await session.scalar(select(func.count(AuditEvent.id)))
            ) == 0
            assert (
                await session.scalar(select(func.count(ProductEvent.id)))
            ) == 0

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))


def test_internal_comp_activation_can_never_be_issued_to_non_internal_buyer(
    monkeypatch,
) -> None:
    async def seed(session) -> None:
        await _seed_comp_context(session, internal_buyer=False)

    async def scenario(session_factory) -> None:
        client = _client()
        response = client.post(
            "/api/admin/autopilot-activations/1/internal-comp",
            headers=_admin_headers(),
            json={"reason_code": "provider_canary"},
        )

        assert response.status_code == 403
        assert (
            response.json()["detail"]
            == "autopilot_comp_internal_buyer_required"
        )
        async with session_factory() as session:
            payment = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalar_one()
            assert payment.provider == "stripe"
            assert payment.status == "not_started"
            assert payment.paid_at is None
            assert (
                await session.scalar(
                    select(func.count(AutopilotActivationPayment.id)).where(
                        AutopilotActivationPayment.provider == "internal_comp"
                    )
                )
            ) == 0
            assert (
                await session.scalar(select(func.count(AuditEvent.id)))
            ) == 0
            assert (
                await session.scalar(select(func.count(ProductEvent.id)))
            ) == 0

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))


def test_admin_issues_idempotent_internal_comp_with_audit_and_analytics_exclusion(
    monkeypatch,
) -> None:
    async def seed(session) -> None:
        await _seed_comp_context(session, internal_buyer=True)

    async def scenario(session_factory) -> None:
        client = _client()
        path = "/api/admin/autopilot-activations/1/internal-comp"
        first = client.post(
            path,
            headers=_admin_headers(),
            json={"reason_code": "provider_canary"},
        )
        second = client.post(
            path,
            headers=_admin_headers(),
            json={"reason_code": "provider_canary"},
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert second.json()["activation_payment_id"] == first.json()[
            "activation_payment_id"
        ]
        payment_gate = first.json()
        assert payment_gate["provider"] == "internal_comp"
        assert payment_gate["mode"] == "comp"
        assert payment_gate["status"] == "paid"
        assert payment_gate["amount_cents"] == 9900
        assert payment_gate["eligible_for_live_outreach"] is True
        assert payment_gate["internal_comp_activation"] is True
        assert payment_gate["revenue_eligible"] is False
        assert payment_gate["payment_collected"] is False
        assert payment_gate["checkout_available"] is False

        async with session_factory() as session:
            payments = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalars().all()
            purchases = (
                await session.execute(select(Purchase))
            ).scalars().all()
            audits = (
                await session.execute(
                    select(AuditEvent).order_by(AuditEvent.id)
                )
            ).scalars().all()
            events = (
                await session.execute(select(ProductEvent))
            ).scalars().all()

            assert len(payments) == 1
            payment = payments[0]
            assert payment.provider == "internal_comp"
            assert payment.mode == "comp"
            assert payment.status == "paid"
            assert payment.paid_at is not None
            assert payment.checkout_session_id is None
            assert payment.payment_intent_id is None
            assert payment.customer_id is None
            assert payment.checkout_url is None
            assert payment.provider_payload_summary_json == {
                "payment_kind": "internal_comp",
                "external_provider_called": False,
                "raw_sensitive_payload_stored": False,
            }
            assert payment.metadata_json["internal_comp_activation"] is True
            assert payment.metadata_json["internal_buyer_verified"] is True
            assert payment.metadata_json["revenue_eligible"] is False
            assert payment.metadata_json["payment_collected"] is False
            assert payment.metadata_json["cash_value_cents"] == 0
            assert purchases == []
            assert [event.event_type for event in audits] == [
                "autopilot.internal_comp_activated",
                "autopilot.internal_comp_reused",
            ]
            assert audits[0].payload_json["revenue_eligible"] is False
            assert audits[0].payload_json["payment_collected"] is False
            assert len(events) == 1
            assert events[0].buyer_id == 1
            assert events[0].vehicle_request_id == 1
            assert events[0].event_name == "autopilot_internal_comp_activated"

        summary = client.get(
            "/api/admin/product-events/summary?since_hours=24",
            headers=_admin_headers(),
        )
        assert summary.status_code == 200, summary.text
        assert summary.json()["total_count"] == 0
        assert summary.json()["excluded_internal_count"] == 1
        assert "autopilot_internal_comp_activated" not in summary.json()[
            "counts_by_event"
        ]

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))


def test_internal_comp_refuses_existing_stripe_activity(monkeypatch) -> None:
    async def seed(session) -> None:
        await _seed_comp_context(session, internal_buyer=True)
        payment = (
            await session.execute(select(AutopilotActivationPayment))
        ).scalar_one()
        payment.status = "checkout_created"
        payment.checkout_session_id = "cs_test_existing"
        payment.checkout_created_at = utc_now()

    async def scenario(session_factory) -> None:
        response = _client().post(
            "/api/admin/autopilot-activations/1/internal-comp",
            headers=_admin_headers(),
            json={},
        )
        assert response.status_code == 409
        assert (
            response.json()["detail"]
            == "autopilot_comp_existing_payment_conflict"
        )
        async with session_factory() as session:
            payment = (
                await session.execute(select(AutopilotActivationPayment))
            ).scalar_one()
            assert payment.provider == "stripe"
            assert payment.status == "checkout_created"
            assert payment.checkout_session_id == "cs_test_existing"

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))
