"""Checkout-return reads use durable, buyer-owned state; no provider calls."""
import asyncio

import pytest
from sqlalchemy import select

from packages.db.models import EntitlementUsage, Purchase, PurchaseProviderEvent
from services.api.security import reset_rate_limit_store
from test_autopilot_activation_queue import (
    _buyer_headers, _client, _run_with_db, _seed_ready_context,
)
from test_purchase_checkout import _checkout_event, _post_event


@pytest.fixture(autouse=True)
def isolated_checkout(monkeypatch):
    reset_rate_limit_store()
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET", "synthetic-return-secret")

    def forbidden_provider(**_kwargs):
        pytest.fail("Checkout recovery must not call Stripe")

    monkeypatch.setattr("services.billing.checkout._create_stripe_checkout_session", forbidden_provider)
    yield
    reset_rate_limit_store()


@pytest.mark.parametrize("package_id", ["deal_check_pass", "closing_shield_only"])
def test_return_recovers_pending_paid_and_refunded_without_mutations(monkeypatch, package_id):
    async def scenario(factory):
        client = _client()
        checkout = {"package_id": package_id, "idempotency_key": "return-recovery", "vehicle_request_id": 1}
        first = client.post("/api/checkout-sessions", headers=_buyer_headers(), json=checkout)
        assert first.status_code == 200
        assert client.post("/api/checkout-sessions", headers=_buyer_headers(), json=checkout).json()["reused"]
        async with factory() as db:
            purchase = (await db.execute(select(Purchase))).scalar_one()

        def recover():
            return client.get("/api/checkout-sessions/purchase", headers=_buyer_headers(),
                              params={"session_id": purchase.checkout_session_id})

        pending = recover()
        assert pending.status_code == 200
        assert pending.headers["cache-control"] == "private, no-store"
        assert pending.json() == {"id": purchase.id, "package_id": package_id,
                                  "status": "checkout_created", "entitlement_status": "pending"}
        paid = _checkout_event(purchase, event_id="evt_recovery_paid")
        assert _post_event(client, paid, "synthetic-return-secret").status_code == 200
        assert _post_event(client, paid, "synthetic-return-secret").status_code == 200
        for _ in range(3):
            assert recover().json()["entitlement_status"] == "active"
            assert recover().json()["status"] == "paid"

        refund = {"id": "evt_recovery_refund", "type": "charge.refunded", "livemode": False,
                  "data": {"object": {"object": "charge", "id": "ch_synthetic", "livemode": False,
                          "payment_intent": paid["data"]["object"]["payment_intent"],
                          "amount": purchase.amount_cents, "amount_refunded": purchase.amount_cents,
                          "currency": "usd", "metadata": paid["data"]["object"]["metadata"]}}}
        assert _post_event(client, refund, "synthetic-return-secret").status_code == 200
        assert _post_event(client, refund, "synthetic-return-secret").status_code == 200
        late_paid = _checkout_event(purchase, event_id="evt_recovery_late_paid")
        assert _post_event(client, late_paid, "synthetic-return-secret").status_code == 200
        assert recover().json()["status"] == "refunded"
        assert recover().json()["entitlement_status"] == "revoked"
        async with factory() as db:
            assert len((await db.execute(select(Purchase))).scalars().all()) == 1
            assert len((await db.execute(select(PurchaseProviderEvent))).scalars().all()) == 3
            assert not (await db.execute(select(EntitlementUsage))).scalars().all()

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_return_lookup_requires_buyer_and_hides_other_buyer_or_missing_session(monkeypatch):
    async def scenario(factory):
        client = _client()
        created = client.post("/api/checkout-sessions", headers=_buyer_headers(), json={
            "package_id": "deal_check_pass", "idempotency_key": "return-owned-session"})
        assert created.status_code == 200
        async with factory() as db:
            purchase = (await db.execute(select(Purchase))).scalar_one()
        route = "/api/checkout-sessions/purchase"
        params = {"session_id": purchase.checkout_session_id}
        assert client.get(route, params=params).status_code == 403
        assert client.get(route, params=params, headers={"x-otdzen-internal-key": "topsecret"}).status_code == 401
        # A client-supplied buyer identifier cannot grant ownership.
        denied = client.get(route, headers=_buyer_headers(2), params={**params, "buyer_id": 1})
        missing = client.get(route, headers=_buyer_headers(2), params={"session_id": "cs_unknown_synthetic"})
        assert denied.status_code == missing.status_code == 404
        assert denied.json() == missing.json() == {"detail": "Purchase not found"}
        for session_id in ("", "x" * 256, "cs_invalid/segment"):
            assert client.get(route, headers=_buyer_headers(), params={"session_id": session_id}).status_code == 422
        async with factory() as db:
            purchase = await db.get(Purchase, purchase.id)
            assert purchase.status == "checkout_created"
            assert purchase.entitlement_status == "pending"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


@pytest.mark.parametrize("status", ["failed", "expired"])
def test_return_lookup_preserves_unsuccessful_terminal_status(monkeypatch, status):
    async def scenario(factory):
        client = _client()
        client.post("/api/checkout-sessions", headers=_buyer_headers(), json={
            "package_id": "deal_check_pass", "idempotency_key": "return-terminal-status"})
        async with factory() as db:
            purchase = (await db.execute(select(Purchase))).scalar_one()
            purchase.status = status
            await db.commit()
        response = client.get("/api/checkout-sessions/purchase", headers=_buyer_headers(),
                              params={"session_id": purchase.checkout_session_id})
        assert response.status_code == 200
        assert response.json()["status"] == status
        assert response.json()["entitlement_status"] == "pending"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
