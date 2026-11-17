import asyncio
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from packages.core.time import utc_now
from packages.db.database import get_db
from packages.db.models import AutopilotActivationPayment, Buyer, ProductEvent, Purchase, VehicleRequest
from services.analytics.events import record_product_event
from services.analytics.funnel import (
    AUDIT_COMPLETED,
    AUDIT_STARTED,
    DEAL_CHECK_BUY_INTENT,
    FUNNEL_COUNTERS,
    build_funnel_summary,
    sanitize_audit_funnel_properties,
    sanitize_deal_check_intent_properties,
)
from services.api.main import app
from services.api.security import reset_rate_limit_store
from test_product_analytics import _admin_headers, _buyer_headers, _client, _engine_session
from test_purchase_checkout import _checkout_event, _post_event


@pytest.mark.parametrize("event_name", [AUDIT_STARTED, AUDIT_COMPLETED])
def test_audit_allowlist_rejects_unknown_nested_sensitive_and_invalid_values(event_name):
    supplied = {
        "acquisition_source": "google", "traffic_type": "public",
        "pasted_text_present": True, "upload_present": False, "vehicle_hint_present": False,
        "artifact_present": False, "quoted_otd_present": True, "clean_otd_present": True,
        "useful_result": True, "source_kind": "text", "confidence_tier": "high",
        "suspicious_flag_count": 2, "missing_line_count": 0,
        "email": "private@example.test", "quote": "private quote", "future_field": "unknown",
        "nested": {"acquisition_source": "google", "email": "private@example.test"},
        "utm_source": "private@example.test", "fbclid": "private-token", "route": "/?token=private",
        "verdict": "arbitrary quote-derived text", "raw_upload": b"private",
    }
    allowed = sanitize_audit_funnel_properties(event_name, supplied)
    expected = {"acquisition_source", "traffic_type"} | (
        {"pasted_text_present", "upload_present", "vehicle_hint_present"} if event_name == AUDIT_STARTED
        else {"artifact_present", "quoted_otd_present", "clean_otd_present", "useful_result", "source_kind", "confidence_tier", "suspicious_flag_count", "missing_line_count"}
    )
    assert set(allowed) == expected
    assert sanitize_audit_funnel_properties(event_name, {"acquisition_source": "x"}) == {"acquisition_source": "x"}
    # Aliases are normalized in the browser; ledger properties accept only the
    # canonical enum, never arbitrary source strings or raw URLs.
    for invalid_source in ("twitter", "x?email=private@example.test", "https://x.com/private", "twitter.com"):
        assert sanitize_audit_funnel_properties(event_name, {"acquisition_source": invalid_source}) == {}
    for key in allowed:
        for invalid in ({"secret": "private"}, ["private"], None, "private@example.test"):
            assert key not in sanitize_audit_funnel_properties(event_name, {key: invalid})
    for key in ("suspicious_flag_count", "missing_line_count"):
        for invalid in (True, -1, 101, 2.5, "2"):
            assert key not in sanitize_audit_funnel_properties(event_name, {key: invalid})
    for key in ("useful_result", "upload_present", "quoted_otd_present"):
        assert key not in sanitize_audit_funnel_properties(event_name, {key: 1})


def test_audit_envelope_drops_caller_identity_route_and_sensitive_metadata():
    async def scenario():
        engine, factory = await _engine_session()
        try:
            async with factory() as db:
                event = await record_product_event(
                    db, event_name=AUDIT_STARTED, actor_type="private@example.test", buyer_id=999,
                    vehicle_request_id=999, anonymous_id="private@example.test", entity_id="private@example.test",
                    entity_type="private", source="https://private.test/?email=private", route="/?token=private",
                    properties={"acquisition_source": "private@example.test", "traffic_type": "private", "unknown": "private"},
                    suppress_errors=False,
                )
                assert event.properties_json == {}
                assert event.buyer_id is event.vehicle_request_id is event.anonymous_id is event.entity_id is None
                assert (event.actor_type, event.entity_type, event.source, event.route) == (
                    "system", "public_audit_session", "public_quote_audit", "/api/public/quote-audit",
                )
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def _purchase(buyer_id, **values):
    return Purchase(buyer_id=buyer_id, package_id="deal_check_pass", package_catalog_version="synthetic",
                    package_snapshot_json={}, amount_cents=1900, currency="usd", mode="live", provider="stripe", **values)


@pytest.mark.parametrize("source", ["google", "x"])
def test_synthetic_api_audit_import_checkout_paid_refund_reconciles_by_source(monkeypatch, source):
    provider_calls = []
    def synthetic_checkout(**kwargs):
        provider_calls.append(kwargs["purchase"].id)
        return {"id": "cs_synthetic_funnel", "url": "https://checkout.stripe.com/c/pay/synthetic-funnel",
                "mode": "payment", "livemode": True, "amount_total": 1900, "currency": "usd"}

    async def scenario():
        engine, factory = await _engine_session()
        async def override_db():
            async with factory() as db:
                yield db
        async def supported_model(**kwargs):
            return True
        try:
            app.dependency_overrides.clear()
            app.dependency_overrides[get_db] = override_db
            reset_rate_limit_store()
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            # Isolated process settings and a replaced provider adapter. This
            # exercises live-record filtering without making any Stripe call.
            secret = "whsec_synthetic_funnel_only"
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "live")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "public")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY", "sk_live_synthetic_funnel_only")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET", secret)
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_STRIPE_PRICE_IDS_JSON", '{"deal_check_pass":"price_synthetic_funnel"}')
            monkeypatch.setattr("services.billing.checkout._create_stripe_checkout_session", synthetic_checkout)
            monkeypatch.setattr("services.api.main.vehicle_catalog_service.is_supported_model", supported_model)
            async with factory() as db:
                db.add(Buyer(id=1, email="buyer@example.com", legal_name="Buyer Example", home_state="TX", active=True))
                await db.commit()
            client = _client()
            audit = client.post("/api/public/quote-audit", data={
                "raw_text": "2026 Toyota RAV4 XLE AWD sale price $40000 doc fee $225 tax $2500 registration $225 OTD $42950",
                "acquisition_source_category": source, "traffic_type_category": "public",
                "email": "private@example.test", "unknown": "private", "utm_campaign": "private",
            })
            assert audit.status_code == 200, audit.text
            session_id = audit.json()["audit_session_id"]
            request_payload = {
                "purchase_state": "TX", "search_city": "Austin", "year_range": "2026", "make": "Toyota",
                "model": "RAV4", "trim": "XLE", "drivetrain": "AWD", "msrp_cap": 43000,
                "target_otd": 41000, "finance_mode": "cash", "radius_miles": 125, "public_audit_session_id": session_id,
            }
            imported = client.post("/api/vehicle-requests", headers=_buyer_headers(), json=request_payload)
            assert imported.status_code == 200, imported.text
            # A repeated import must not multiply audit or payment stages.
            assert client.post("/api/vehicle-requests", headers=_buyer_headers(), json=request_payload).status_code == 200
            checkout_payload = {"package_id": "deal_check_pass", "vehicle_request_id": imported.json()["id"], "idempotency_key": "synthetic-funnel"}
            checkout = client.post("/api/checkout-sessions", headers=_buyer_headers(), json=checkout_payload)
            assert checkout.status_code == 200, checkout.text
            assert client.post("/api/checkout-sessions", headers=_buyer_headers(), json=checkout_payload).status_code == 200
            assert len(provider_calls) == 1
            async with factory() as db:
                purchase = (await db.scalars(select(Purchase))).one()
            paid = _checkout_event(purchase, event_id="evt_synthetic_funnel_paid", livemode=True)
            assert _post_event(client, paid, secret).json()["purchase"]["status"] == "paid"
            assert _post_event(client, paid, secret).status_code == 200
            assert _post_event(client, _checkout_event(purchase, event_id="evt_synthetic_funnel_paid_again", livemode=True), secret).status_code == 200
            refund = {"id": "evt_synthetic_funnel_refund", "type": "charge.refunded", "livemode": True, "data": {"object": {
                "object": "charge", "id": "ch_synthetic_funnel", "livemode": True, "amount": 1900,
                "amount_refunded": 1900, "currency": "usd", "payment_intent": paid["data"]["object"]["payment_intent"],
                "metadata": paid["data"]["object"]["metadata"],
            }}}
            assert _post_event(client, refund, secret).json()["purchase"]["status"] == "refunded"
            assert _post_event(client, refund, secret).status_code == 200
            async with factory() as db:
                completion = (await db.scalars(select(ProductEvent).where(ProductEvent.event_name == AUDIT_COMPLETED))).one()
                assert completion.properties_json["useful_result"] is True
                assert "private" not in json.dumps(completion.properties_json)
            response = client.get("/api/admin/product-events/summary", headers=_admin_headers())
            assert response.status_code == 200, response.text
            assert response.json()["funnel_by_source"] == [{
                "acquisition_source": source, **dict.fromkeys(FUNNEL_COUNTERS, 0),
                "audit_started": 1, "audit_completed": 1, "useful_result": 1,
                "deal_check_checkout_started": 1, "deal_check_paid": 1, "deal_check_refunded": 1,
            }]
            assert client.get("/api/admin/product-events/summary").status_code in {401, 403}
        finally:
            app.dependency_overrides.clear()
            reset_rate_limit_store()
            await engine.dispose()
    asyncio.run(scenario())


def test_funnel_excludes_internal_marked_test_and_mock_payments_and_keeps_windows():
    async def scenario():
        engine, factory = await _engine_session()
        now = utc_now()
        old = now - timedelta(days=3)
        try:
            async with factory() as db:
                db.add_all([Buyer(id=1, email="buyer@example.com"), Buyer(id=2, email="qa@mock.com")])
                await db.flush()
                for sid, buyer_id, traffic in (("public", 1, "public"), ("internal", 2, "public"), ("marked", 1, "test")):
                    db.add_all([
                        ProductEvent(event_name=AUDIT_STARTED, anonymous_id=sid, created_at=old, properties_json={"acquisition_source": "bing", "traffic_type": traffic}),
                        ProductEvent(event_name=AUDIT_COMPLETED, anonymous_id=sid, created_at=now, properties_json={"useful_result": True}),
                        ProductEvent(event_name="public_quote_audit_converted_to_request", buyer_id=buyer_id, anonymous_id=sid, created_at=old + timedelta(minutes=1)),
                    ])
                # Marked test imports do not steal attribution for the live buyer.
                # Request scoping below selects only the intended import.
                request = VehicleRequest(id=10, buyer_id=1, make="Toyota", model="RAV4", year_range="2026", finance_mode="cash")
                db.add(request)
                await db.flush()
                db.add(ProductEvent(event_name="public_quote_audit_converted_to_request", buyer_id=1, vehicle_request_id=10,
                                    anonymous_id="public", created_at=old + timedelta(minutes=2)))
                db.add_all([
                    _purchase(1, vehicle_request_id=10, idempotency_key="live", checkout_created_at=old + timedelta(minutes=5), paid_at=old + timedelta(minutes=6), refunded_at=now, payment_intent_id="pi_synthetic"),
                    _purchase(2, idempotency_key="internal", checkout_created_at=now, paid_at=now),
                    _purchase(1, idempotency_key="unlinked", checkout_created_at=old - timedelta(days=1), paid_at=now),
                ])
                mock = _purchase(1, idempotency_key="mock", checkout_created_at=now, paid_at=now)
                mock.mode = "mock"
                db.add(mock)
                stripe_test = _purchase(1, idempotency_key="stripe-test", checkout_created_at=now, paid_at=now)
                stripe_test.mode = "test"
                db.add(stripe_test)
                other_currency = _purchase(1, idempotency_key="other-currency", checkout_created_at=now, paid_at=now)
                other_currency.currency = "eur"
                db.add(other_currency)
                for index in (1, 2):
                    db.add(AutopilotActivationPayment(buyer_id=1, vehicle_request_id=10, activation_request_id=index,
                               idempotency_key=f"pilot-{index}", mode="live", provider="stripe", amount_cents=9900,
                               payment_intent_id="pi_synthetic_pilot", checkout_created_at=old + timedelta(hours=1), paid_at=now, refunded_at=now))
                await db.commit()
                result = await build_funnel_summary(db, since=now - timedelta(days=1), until=now + timedelta(seconds=1))
                rows = {row["acquisition_source"]: row for row in result}
                assert rows["bing"] == {"acquisition_source": "bing", **dict.fromkeys(FUNNEL_COUNTERS, 0),
                                        "audit_completed": 1, "useful_result": 1, "deal_check_refunded": 1, "pilot_paid": 1, "pilot_refunded": 1}
                assert rows["unattributed"]["deal_check_paid"] == 1
                assert sum(row["deal_check_paid"] for row in result) == 1
                assert not any("@" in str(value) or "pi_" in str(value) for row in result for value in row.values())
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def test_failed_audit_retains_only_started_stage_and_rejects_unknown_source(monkeypatch):
    async def scenario():
        engine, factory = await _engine_session()
        async def override_db():
            async with factory() as db:
                yield db
        try:
            app.dependency_overrides[get_db] = override_db
            reset_rate_limit_store()
            response = _client().post("/api/public/quote-audit", data={"acquisition_source_category": "private@example.test"})
            assert response.status_code == 400
            async with factory() as db:
                events = list((await db.scalars(select(ProductEvent))).all())
                assert len(events) == 1 and events[0].event_name == AUDIT_STARTED
                assert events[0].properties_json["acquisition_source"] == "unattributed"
                assert "private" not in json.dumps(events[0].properties_json)
            low_confidence = _client().post("/api/public/quote-audit", data={"raw_text": "No quote totals provided."})
            assert low_confidence.status_code == 200
            async with factory() as db:
                completed = (await db.scalars(select(ProductEvent).where(ProductEvent.event_name == AUDIT_COMPLETED))).one()
                assert completed.properties_json["useful_result"] is False
        finally:
            app.dependency_overrides.clear()
            reset_rate_limit_store()
            await engine.dispose()
    asyncio.run(scenario())


@pytest.mark.parametrize("section", [
    "home_hero", "home_pricing_card", "home_deal_check_details", "audit_deal_check_details",
])
def test_deal_check_intent_uses_closed_properties(section):
    assert sanitize_deal_check_intent_properties({
        "source_section": section, "acquisition_source": "x", "traffic_type": "public",
        "buyer_id": 42, "visitor_id": "private", "email": "private@example.test",
        "name": "Private Name", "vin": "1PRIVATE", "utm_source": "private",
        "url": "https://example.test/?email=private", "nested": {"source_section": section},
    }) == {"source_section": section, "acquisition_source": "x", "traffic_type": "public"}
    assert sanitize_deal_check_intent_properties({
        "source_section": ["home_hero"], "acquisition_source": "twitter",
        "traffic_type": "private@example.test",
    }) == {}
    assert sanitize_deal_check_intent_properties([section]) == {}


def test_deal_check_intent_public_endpoint_persists_only_closed_anonymous_data(monkeypatch):
    async def scenario():
        engine, factory = await _engine_session()

        async def override_db():
            async with factory() as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, override_db)
        monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
        reset_rate_limit_store()
        try:
            endpoint = "/api/public/deal-check-intent"
            client = _client()
            payload = {
                "source_section": "home_hero", "acquisition_source": "x", "traffic_type": "public",
                "buyer_id": 123, "visitor_id": "private", "email": "private@example.test",
                "vin": "PRIVATEVIN", "source": "https://example.test/?email=private",
            }
            for post in (
                client.post(endpoint + "?private=query", json=payload, headers={
                    "referer": "https://example.test/?email=private",
                    "x-otdzen-buyer-id": "123",
                }),
                client.post(endpoint, json=payload),
                client.post(endpoint, json={**payload, "traffic_type": "test"}),
                client.post(endpoint, json={**payload, "source_section": "other"}),
                client.post(endpoint, json={**payload, "huge": "x" * 4096}),
                client.post(endpoint, content=b"{not json", headers={"content-type": "application/json"}),
                client.post(endpoint, content=json.dumps(payload), headers={"content-type": "text/plain"}),
            ):
                assert post.status_code == 204, post.text
                assert not post.content

            async with factory() as db:
                records = (await db.scalars(select(ProductEvent).order_by(ProductEvent.id))).all()
                assert len(records) == 3
                for row, traffic in zip(records, ("public", "public", "test")):
                    assert row.event_name == DEAL_CHECK_BUY_INTENT
                    assert row.properties_json == {
                        "source_section": "home_hero", "acquisition_source": "x", "traffic_type": traffic,
                    }
                    assert row.buyer_id is row.anonymous_id is row.vehicle_request_id is None
                    assert row.entity_id is row.entity_type is row.source is row.route is None

            summary = client.get("/api/admin/product-events/summary", headers=_admin_headers())
            assert summary.status_code == 200, summary.text
            assert summary.json()["funnel_by_source"] == [{
                "acquisition_source": "x", **dict.fromkeys(FUNNEL_COUNTERS, 0),
                "deal_check_buy_intent": 2,
            }]
        finally:
            reset_rate_limit_store()
            await engine.dispose()
    asyncio.run(scenario())


def test_deal_check_intent_ledger_envelope_rejects_caller_supplied_identity():
    async def scenario():
        engine, factory = await _engine_session()
        try:
            async with factory() as db:
                event = await record_product_event(
                    db, event_name=DEAL_CHECK_BUY_INTENT, actor_type="private@example.test",
                    buyer_id=123, anonymous_id="private", vehicle_request_id=123, entity_type="buyer",
                    entity_id=123, source="https://example.test/private", route="/?token=secret",
                    properties={"source_section": "audit_deal_check_details", "email": "private@example.test"},
                    suppress_errors=False,
                )
                assert event.actor_type == "system"
                assert event.buyer_id is event.anonymous_id is event.vehicle_request_id is None
                assert event.entity_type is event.entity_id is event.source is event.route is None
                assert event.properties_json == {"source_section": "audit_deal_check_details"}
        finally:
            await engine.dispose()
    asyncio.run(scenario())
