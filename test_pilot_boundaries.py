import asyncio

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from sqlalchemy import select

from packages.db.database import get_db
from packages.db.models import Buyer, PilotRefund
from services.api.pilot import build_pilot_router
from services.billing.autopilot_activation import autopilot_stripe_config
from services.pilot.lifecycle import cancel
from services.pilot.refunds import process_refund, queue_confirmed_duplicate
from services.pilot.reports import complete_report
from test_pilot_lifecycle import engagement, scenario


def test_refund_unknown_outcome_never_reposts(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    class Uncertain:
        calls = 0
        async def create(self, **kwargs):
            self.calls += 1
            raise TimeoutError("synthetic response lost after provider accepted")
    async def check(db, buyer, vehicle, _factory):
        row, payment = await engagement(db, buyer, vehicle)
        await cancel(db, row)
        refund = (await db.execute(select(PilotRefund))).scalar_one()
        await db.commit()
        client = Uncertain()
        assert await process_refund(db, refund.id, client=client) == "review_required"
        assert await process_refund(db, refund.id, client=client) == "review_required"
        assert client.calls == 1 and payment.status == "paid"
    asyncio.run(scenario(check))


def test_included_closing_shield_uses_zero_dollar_scoped_grant():
    from packages.db.models import Purchase
    from services.billing.entitlements import resolve_entitlement, consume_entitlement
    from services.pilot.lifecycle import synchronize_payment
    async def check(db, buyer, vehicle, _factory):
        row, payment = await engagement(db, buyer, vehicle)
        await synchronize_payment(db, row)
        grant = (await db.execute(select(Purchase))).scalar_one()
        assert grant.amount_cents == 0 and grant.checkout_session_id is None
        resolution = await resolve_entitlement(db, buyer_id=buyer.id, capability="closing_shield", vehicle_request_id=vehicle.id)
        assert resolution.enabled and resolution.purchase.id == grant.id
        assert not (await resolve_entitlement(db, buyer_id=999, capability="closing_shield", vehicle_request_id=vehicle.id)).enabled
        assert not (await resolve_entitlement(db, buyer_id=buyer.id, capability="autopilot_request", vehicle_request_id=vehicle.id)).enabled
        use = await consume_entitlement(db, buyer_id=buyer.id, capability="closing_shield", vehicle_request_id=vehicle.id,
            idempotency_key="synthetic-closing-use", resource_type="closing_audit", resource_id="synthetic")
        assert use.purchase_id == grant.id
        payment.status = "refunded"
        await db.flush()
        assert not (await resolve_entitlement(db, buyer_id=buyer.id, capability="closing_shield", vehicle_request_id=vehicle.id)).enabled
    asyncio.run(scenario(check))


def test_duplicate_charge_refund_preserves_original_entitlement(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "mock")
    class RefundClient:
        async def create(self, **kwargs):
            assert kwargs["payment_intent"] == "pi_duplicate"
            return {"object": "refund", "id": "re_duplicate", "status": "succeeded",
                "payment_intent": "pi_duplicate", "amount": 9900, "currency": "usd"}
    async def check(db, buyer, vehicle, _factory):
        row, payment = await engagement(db, buyer, vehicle)
        obj = {"object": "payment_intent", "id": "pi_duplicate", "status": "succeeded", "amount": 9900,
            "amount_received": 9900, "currency": "usd", "metadata": {
                "activation_payment_id": str(payment.id), "activation_request_id": str(payment.activation_request_id),
                "vehicle_request_id": str(vehicle.id), "buyer_id": str(buyer.id), "beta_policy_version": payment.beta_policy_version}}
        event = {"id": "evt_duplicate", "type": "payment_intent.succeeded", "livemode": False, "data": {"object": obj}}
        config = autopilot_stripe_config()
        assert await queue_confirmed_duplicate(db, payment, event=event, obj=obj, config=config)
        assert await queue_confirmed_duplicate(db, payment, event=event, obj=obj, config=config)
        wrong = {**obj, "id": "pi_unrelated", "metadata": {**obj["metadata"], "buyer_id": "999"}}
        assert not await queue_confirmed_duplicate(db, payment, event=event, obj=wrong, config=config)
        refund = (await db.execute(select(PilotRefund))).scalar_one()
        await db.commit()
        assert await process_refund(db, refund.id, client=RefundClient()) == "succeeded"
        assert payment.status == "paid" and payment.payment_intent_id == "pi_synthetic"
    asyncio.run(scenario(check))


def test_buyer_report_http_scope_and_operator_usage():
    async def check(db, buyer, vehicle, factory):
        row, payment = await engagement(db, buyer, vehicle)
        await cancel(db, row)
        await complete_report(db, row)
        db.add(Buyer(id=2, email="other@example.test", home_state="TX"))
        await db.commit()
        app = FastAPI()
        async def auth(request, session):
            if request.headers.get("X-Test-Buyer") not in {"1", "2"}:
                raise HTTPException(401)
            return await session.get(Buyer, int(request.headers["X-Test-Buyer"]))
        def operator(request):
            if request.headers.get("X-Test-Operator") != "synthetic":
                raise HTTPException(403)
        async def database():
            async with factory() as session:
                yield session
        app.include_router(build_pilot_router(auth, operator))
        app.dependency_overrides[get_db] = database
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            base = f"/api/pilot/engagements/{row.id}"
            for suffix in ("", "/report", "/report.pdf"):
                assert (await client.get(base + suffix)).status_code == 401
                assert (await client.get(base + suffix, headers={"X-Test-Buyer": "2"})).status_code == 404
                assert (await client.get(base + suffix, headers={"X-Test-Buyer": "1"})).status_code == 200
            pdf = await client.get(base + "/report.pdf", headers={"X-Test-Buyer": "1"})
            assert pdf.content.startswith(b"%PDF-") and pdf.headers["cache-control"] == "no-store"
            assert (await client.post(base + "/cancel", headers={"X-Test-Buyer": "2"})).status_code == 404
            path = f"/api/pilot/operator/engagements/{row.id}/usage"
            payload = {"idempotency_key": "synthetic-usage-0001", "source_reference": "synthetic-billing", "cost_cents": 12, "owner_minutes": 3}
            assert (await client.post(path, json=payload)).status_code == 403
            response = await client.post(path, json=payload, headers={"X-Test-Operator": "synthetic"})
            assert response.status_code == 200, response.text
            replay = await client.post(path, json=payload, headers={"X-Test-Operator": "synthetic"})
            assert replay.json()["replayed"]
            conflict = await client.post(path, json={**payload, "cost_cents": 13}, headers={"X-Test-Operator": "synthetic"})
            assert conflict.status_code == 409
    asyncio.run(scenario(check))
