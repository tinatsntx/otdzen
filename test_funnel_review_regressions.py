"""Synthetic regressions for the privacy and query-bounding review findings."""
import asyncio
import json
from datetime import timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event, select

from packages.core.time import utc_now
from packages.db.database import get_db
from packages.db.models import Artifact, AuditEvent, Buyer, ProductEvent, VehicleRequest
from services.analytics.funnel import AUDIT_COMPLETED, AUDIT_IMPORTED, AUDIT_STARTED, FUNNEL_COUNTERS, build_funnel_summary
from services.api.main import app
from services.api.security import reset_rate_limit_store
from test_funnel_measurement import _purchase
from test_product_analytics import _engine_session

IP = "198.51.100.42"
HINT = "2026 Toyota RAV4 XLE synthetic-private-hint person@example.invalid"
QUOTE = "2026 Toyota RAV4 XLE AWD sale price $40000 doc fee $225 tax $2500 registration $225 OTD $42950"


def _client():
    return TestClient(app, base_url="https://api.otdzen.app", client=(IP, 50000), raise_server_exceptions=False)


@pytest.mark.parametrize("failure,expected_status", [
    ("empty_text", 400), ("empty_file", 400), ("oversized", 413),
    ("unsupported", 400), ("unreadable_pdf", 400), ("empty_extraction", 400),
    ("parser_rejected", 422), ("parser_exception", 500),
])
def test_failed_audit_persists_only_allowlisted_start_across_all_ledgers(monkeypatch, failure, expected_status):
    async def scenario():
        engine, factory = await _engine_session()
        async def override_db():
            async with factory() as db:
                yield db
        async def reject_parse(**kwargs):
            if failure == "parser_rejected":
                raise HTTPException(status_code=422, detail="Synthetic parser rejection")
            raise RuntimeError("Synthetic parser failure")
        try:
            app.dependency_overrides.clear()
            app.dependency_overrides[get_db] = override_db
            reset_rate_limit_store()
            data = {"vehicle_hint": HINT, "acquisition_source_category": "x", "traffic_type_category": "test", "unknown": "not-allowed"}
            files = None
            if failure == "empty_text":
                data["raw_text"] = "  "
            else:
                content, name, mime = QUOTE.encode(), "synthetic-private-upload.txt", "text/plain"
                if failure == "empty_file":
                    content = b""
                elif failure == "oversized":
                    monkeypatch.setattr("services.api.main.artifact_size_limit_bytes", lambda: 16)
                elif failure == "unsupported":
                    content, name, mime = b"\x00\x01\x02", "synthetic-private-upload.exe", "application/octet-stream"
                elif failure == "unreadable_pdf":
                    content, name, mime = b"synthetic invalid pdf", "synthetic-private-upload.pdf", "application/pdf"
                elif failure == "empty_extraction":
                    content = b"  \n\t"
                elif failure.startswith("parser_"):
                    monkeypatch.setattr("services.api.main.build_public_quote_audit", reject_parse)
                files = {"file": (name, content, mime)}
            response = _client().post("/api/public/quote-audit", data=data, files=files)
            assert response.status_code == expected_status, response.text
            # Read fresh sessions after request teardown, not the analytics DTO.
            async with factory() as db:
                audits = list((await db.scalars(select(AuditEvent))).all())
                artifacts = list((await db.scalars(select(Artifact))).all())
                products = list((await db.scalars(select(ProductEvent))).all())
                assert audits == [], f"failed {failure} retained operational audit rows: {[(row.actor_id, row.payload_json) for row in audits]}"
                assert artifacts == [], f"failed {failure} retained an upload artifact"
                assert len(products) == 1 and products[0].event_name == AUDIT_STARTED
                product = products[0]
                assert product.properties_json == {
                    "acquisition_source": "x", "traffic_type": "test", "vehicle_hint_present": True,
                    "pasted_text_present": False, "upload_present": files is not None,
                }
                stored = json.dumps({column.name: getattr(product, column.name) for column in ProductEvent.__table__.columns}, default=str)
                for sensitive in (IP, HINT, "person@example.invalid", "synthetic-private-upload", QUOTE, "not-allowed"):
                    assert sensitive not in stored
        finally:
            app.dependency_overrides.clear()
            reset_rate_limit_store()
            await engine.dispose()
    asyncio.run(scenario())


@pytest.mark.parametrize("upload", [False, True])
def test_successful_audit_preserves_existing_operational_records_and_saved_result(monkeypatch, upload):
    async def scenario():
        engine, factory = await _engine_session()
        async def override_db():
            async with factory() as db:
                yield db
        try:
            app.dependency_overrides.clear()
            app.dependency_overrides[get_db] = override_db
            reset_rate_limit_store()
            data = {"vehicle_hint": HINT, "acquisition_source_category": "x", "traffic_type_category": "test"}
            files = {"file": ("synthetic-quote.txt", QUOTE.encode(), "text/plain")} if upload else None
            if not upload:
                data["raw_text"] = QUOTE
            client = _client()
            response = client.post("/api/public/quote-audit", data=data, files=files)
            assert response.status_code == 200, response.text
            session_id = response.json()["audit_session_id"]
            saved = client.get(f"/api/public/quote-audit/{session_id}")
            assert saved.status_code == 200 and saved.json() == response.json()
            async with factory() as db:
                started = (await db.scalars(select(AuditEvent).where(AuditEvent.event_type == "public_audit.started"))).one()
                assert started.actor_id == IP and started.payload_json["vehicle_hint"] == HINT
                assert len(list((await db.scalars(select(Artifact))).all())) == int(upload)
                products = list((await db.scalars(select(ProductEvent).order_by(ProductEvent.id))).all())
                assert [row.event_name for row in products] == [AUDIT_STARTED, AUDIT_COMPLETED]
                assert products[1].properties_json["useful_result"] is True
                assert HINT not in json.dumps([row.properties_json for row in products])
        finally:
            app.dependency_overrides.clear()
            reset_rate_limit_store()
            await engine.dispose()
    asyncio.run(scenario())


def test_summary_reads_window_stages_and_only_relevant_cross_window_context():
    async def scenario():
        engine, factory = await _engine_session()
        until = utc_now()
        since = until - timedelta(hours=24)
        old = since - timedelta(days=60)
        epsilon = timedelta(microseconds=1)
        unrelated_ids = set()
        try:
            async with factory() as db:
                db.add_all([Buyer(id=1, email="buyer@example.com"), Buyer(id=2, email="qa@mock.com")])
                db.add(VehicleRequest(id=1, buyer_id=1, make="Toyota", model="RAV4", year_range="2026", finance_mode="cash"))
                await db.flush()
                rows = [
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="old-x", created_at=old, properties_json={"acquisition_source": "x"}),
                    ProductEvent(event_name=AUDIT_COMPLETED, anonymous_id="old-x", created_at=since, properties_json={"useful_result": True}),
                    ProductEvent(event_name=AUDIT_IMPORTED, anonymous_id="old-x", buyer_id=1, vehicle_request_id=1, created_at=old + timedelta(hours=1)),
                    # A later import must not steal the request's old checkout.
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="later-google", created_at=old + timedelta(hours=2), properties_json={"acquisition_source": "google"}),
                    ProductEvent(event_name=AUDIT_IMPORTED, anonymous_id="later-google", buyer_id=1, vehicle_request_id=1, created_at=old + timedelta(hours=3)),
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="old-internal", created_at=old, properties_json={"acquisition_source": "facebook"}),
                    ProductEvent(event_name=AUDIT_COMPLETED, anonymous_id="old-internal", created_at=since, properties_json={"useful_result": True}),
                    ProductEvent(event_name=AUDIT_IMPORTED, anonymous_id="old-internal", buyer_id=2, created_at=old + timedelta(hours=1)),
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="old-test", created_at=old, properties_json={"acquisition_source": "instagram", "traffic_type": "test"}),
                    ProductEvent(event_name=AUDIT_COMPLETED, anonymous_id="old-test", created_at=until, properties_json={"useful_result": True}),
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="left-boundary", created_at=since, properties_json={"acquisition_source": "bing"}),
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="right-boundary", created_at=until, properties_json={"acquisition_source": "bing"}),
                ]
                irrelevant = [
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="before-window", created_at=since - epsilon),
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="after-window", created_at=until + epsilon),
                    ProductEvent(event_name=AUDIT_COMPLETED, anonymous_id="old-x", created_at=old + timedelta(minutes=1)),
                ]
                irrelevant += [ProductEvent(event_name=name, anonymous_id=f"unrelated-{index}", created_at=old)
                               for index in range(30) for name in (AUDIT_STARTED, AUDIT_COMPLETED, AUDIT_IMPORTED)]
                db.add_all(rows + irrelevant)
                db.add(_purchase(1, vehicle_request_id=1, idempotency_key="cross-window", checkout_created_at=old + timedelta(hours=2), paid_at=since, refunded_at=until))
                await db.commit()
                unrelated_ids.update(row.id for row in irrelevant)
            async with factory() as db:
                loaded = set()
                def track_load(session, record):
                    if isinstance(record, ProductEvent):
                        loaded.add(record.id)
                event.listen(db.sync_session, "loaded_as_persistent", track_load)
                summary = await build_funnel_summary(db, since=since, until=until)
                assert summary == [
                    {"acquisition_source": "bing", **dict.fromkeys(FUNNEL_COUNTERS, 0), "audit_started": 2},
                    {"acquisition_source": "x", **dict.fromkeys(FUNNEL_COUNTERS, 0), "audit_completed": 1, "useful_result": 1,
                     "deal_check_paid": 1, "deal_check_refunded": 1},
                ]
                assert not (loaded & unrelated_ids), "summary materialized history unrelated to the window or attribution"
                assert len(loaded) <= len(rows)
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def test_empty_window_does_not_materialize_historical_product_events():
    async def scenario():
        engine, factory = await _engine_session()
        until = utc_now()
        since = until - timedelta(hours=24)
        try:
            async with factory() as db:
                db.add_all([ProductEvent(event_name=name, anonymous_id=f"old-{index}", created_at=since - timedelta(days=10))
                            for index in range(20) for name in (AUDIT_STARTED, AUDIT_COMPLETED, AUDIT_IMPORTED)])
                await db.commit()
            async with factory() as db:
                loaded = []
                event.listen(db.sync_session, "loaded_as_persistent", lambda session, row: loaded.append(row) if isinstance(row, ProductEvent) else None)
                assert await build_funnel_summary(db, since=since, until=until) == []
                assert loaded == [], "empty window must not load the historical ledger"
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def test_cross_window_import_lookup_keeps_cutoff_ties_and_request_account_scopes():
    async def scenario():
        engine, factory = await _engine_session()
        until = utc_now()
        since = until - timedelta(hours=24)
        checkout = since - timedelta(days=10)
        epsilon = timedelta(microseconds=1)
        try:
            async with factory() as db:
                db.add(Buyer(id=1, email="buyer@example.com"))
                db.add_all([VehicleRequest(id=index, buyer_id=1, make="Toyota", model="RAV4", year_range="2026", finance_mode="cash")
                            for index in (1, 2, 3)])
                await db.flush()
                for sid, source, request_id, imported_at in (
                    ("first", "x", 1, checkout),
                    ("last-tie", "bing", 1, checkout),
                    ("other-request", "referral", 2, checkout),
                    ("later", "google", 1, checkout + epsilon),
                    ("future", "facebook", 1, until + epsilon),
                ):
                    db.add_all([
                        ProductEvent(event_name=AUDIT_STARTED, anonymous_id=sid, created_at=checkout - timedelta(hours=1), properties_json={"acquisition_source": source}),
                        ProductEvent(event_name=AUDIT_IMPORTED, anonymous_id=sid, buyer_id=1, vehicle_request_id=request_id, created_at=imported_at),
                    ])
                    await db.flush()
                db.add_all([
                    _purchase(1, vehicle_request_id=1, idempotency_key="request-scope", checkout_created_at=checkout, paid_at=until),
                    _purchase(1, idempotency_key="account-scope", checkout_created_at=checkout + timedelta(hours=1), paid_at=until),
                    _purchase(1, vehicle_request_id=3, idempotency_key="no-matching-request", checkout_created_at=checkout, paid_at=until),
                ])
                await db.commit()
            async with factory() as db:
                result = await build_funnel_summary(db, since=since, until=until)
                assert {row["acquisition_source"]: row["deal_check_paid"] for row in result} == {"bing": 1, "google": 1, "unattributed": 1}
                assert all(row["deal_check_checkout_started"] == 0 for row in result)
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def test_active_session_does_not_materialize_repeated_historical_imports():
    async def scenario():
        engine, factory = await _engine_session()
        until = utc_now()
        since = until - timedelta(hours=24)
        old = since - timedelta(days=10)
        try:
            async with factory() as db:
                db.add(Buyer(id=1, email="buyer@example.com"))
                db.add_all([
                    ProductEvent(event_name=AUDIT_STARTED, anonymous_id="repeated", created_at=old, properties_json={"acquisition_source": "x"}),
                    ProductEvent(event_name=AUDIT_COMPLETED, anonymous_id="repeated", created_at=since, properties_json={"useful_result": True}),
                ])
                db.add_all([ProductEvent(event_name=AUDIT_IMPORTED, anonymous_id="repeated", buyer_id=1, created_at=old + timedelta(seconds=index))
                            for index in range(100)])
                db.add(_purchase(1, idempotency_key="repeated", checkout_created_at=old + timedelta(hours=1), paid_at=until))
                await db.commit()
            async with factory() as db:
                loaded = []
                event.listen(db.sync_session, "loaded_as_persistent", lambda session, row: loaded.append(row.id) if isinstance(row, ProductEvent) else None)
                assert await build_funnel_summary(db, since=since, until=until) == [{
                    "acquisition_source": "x", **dict.fromkeys(FUNNEL_COUNTERS, 0), "audit_completed": 1,
                    "useful_result": 1, "deal_check_paid": 1,
                }]
                assert len(loaded) <= 4, "only stage, first start, latest payment import and distinct ownership link are needed"
        finally:
            await engine.dispose()
    asyncio.run(scenario())
