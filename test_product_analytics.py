import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import Buyer, Conversation, Dealer, Message, ProductEvent, VehicleRequest
from services.analytics.events import record_product_event, sanitize_product_event_properties
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _admin_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "admin@otdzen.app",
        "x-otdzen-operator-name": "Admin",
        "x-otdzen-operator-role": "admin",
    }


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer Example",
    }


async def _engine_session():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, session_factory


def test_product_event_sanitizer_removes_sensitive_keys_and_coerces_values():
    class NotJson:
        def __str__(self) -> str:
            return "not-json"

    sanitized = sanitize_product_event_properties(
        {
            "safe_count": 2,
            "email": "buyer@example.com",
            "nested": {
                "phone_number": "+15551234567",
                "safe_label": "kept",
                "body_html": "<p>dealer message</p>",
            },
            "items": [{"token_value": "secret-token", "name": "quote"}],
            "bad_float": float("nan"),
            "object": NotJson(),
            "raw_text": "full quote text",
            "document_type": "buyers_order",
            "email_draft_created": False,
            "email_provider_called": False,
            "webhook_payload": {"anything": True},
        }
    )

    assert sanitized["safe_count"] == 2
    assert sanitized["email_draft_created"] is False
    assert sanitized["email_provider_called"] is False
    assert sanitized["nested"] == {"safe_label": "kept"}
    assert sanitized["items"] == [{"name": "quote"}]
    assert sanitized["bad_float"] is None
    assert sanitized["object"] == "not-json"
    assert "email" not in sanitized
    assert "raw_text" not in sanitized
    assert "document_type" not in sanitized
    assert "webhook_payload" not in sanitized


def test_record_product_event_persists_sanitized_payload():
    async def scenario():
        engine, session_factory = await _engine_session()
        try:
            async with session_factory() as session:
                event = await record_product_event(
                    session,
                    event_name="quote_verified",
                    actor_type="buyer",
                    buyer_id=None,
                    entity_type="quote",
                    entity_id=42,
                    properties={"safe": "yes", "authorization": "Bearer secret"},
                    suppress_errors=False,
                )
                await session.commit()
                assert event is not None

            async with session_factory() as session:
                stored = (await session.execute(select(ProductEvent))).scalar_one()
                assert stored.event_name == "quote_verified"
                assert stored.entity_type == "quote"
                assert stored.entity_id == "42"
                assert stored.properties_json == {"safe": "yes"}
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_operator_product_event_keeps_only_safe_update_flags():
    async def scenario():
        engine, session_factory = await _engine_session()
        try:
            async with session_factory() as session:
                event = await record_product_event(
                    session,
                    event_name="launch_interest_operator_updated",
                    actor_type="operator",
                    entity_type="launch_interest",
                    entity_id=7,
                    source="operator_launch_interest_queue",
                    route="/api/admin/launch-interest/7",
                    properties={
                        "package_id": "autopilot_buy",
                        "previous_status": "new",
                        "status": "reviewed",
                        "status_changed": True,
                        "note_changed": True,
                        "note_present": True,
                        "reviewed_at_recorded": True,
                        "payment_collected": False,
                        "checkout_session_created": False,
                        "subscription_started": False,
                        "dealer_outreach_started": False,
                        "email": "buyer@example.com",
                        "phone": "214-555-0199",
                        "raw_text": "internal note body",
                    },
                    suppress_errors=False,
                )
                await session.commit()
                assert event is not None

            async with session_factory() as session:
                stored = (await session.execute(select(ProductEvent))).scalar_one()
                assert stored.event_name == "launch_interest_operator_updated"
                assert stored.entity_type == "launch_interest"
                assert stored.entity_id == "7"
                assert stored.properties_json == {
                    "package_id": "autopilot_buy",
                    "previous_status": "new",
                    "status": "reviewed",
                    "status_changed": True,
                    "note_changed": True,
                    "note_present": True,
                    "reviewed_at_recorded": True,
                    "payment_collected": False,
                    "checkout_session_created": False,
                    "subscription_started": False,
                    "dealer_outreach_started": False,
                }
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_product_event_summary_is_protected_and_counts(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        ProductEvent(
                            event_name="public_quote_audit_started",
                            source="public_quote_audit",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                        ProductEvent(
                            event_name="vehicle_request_created",
                            buyer_id=1,
                            vehicle_request_id=1,
                            source="buyer_workspace",
                            created_at=utc_now() - timedelta(hours=2),
                            properties_json={},
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            blocked = client.get(
                "/api/admin/product-events/summary",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            assert blocked.status_code == 403

            response = client.get("/api/admin/product-events/summary?since_hours=24", headers=_admin_headers())
            assert response.status_code == 200
            payload = response.json()
            assert payload["total_count"] == 2
            assert payload["counts_by_event"] == {
                "public_quote_audit_started": 1,
                "vehicle_request_created": 1,
            }
            assert sum(item["count"] for item in payload["counts_by_day"]) == 2

            filtered = client.get(
                "/api/admin/product-events/summary?since_hours=24&event_name=vehicle_request_created",
                headers=_admin_headers(),
            )
            assert filtered.status_code == 200
            assert filtered.json()["total_count"] == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_product_event_summary_excludes_internal_buyer_and_request_events(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                live_buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer Example", home_state="TX", active=True)
                internal_buyer = Buyer(
                    id=2,
                    email="codex-check-demo@mock.com",
                    legal_name="Codex Verification Buyer",
                    home_state="TX",
                    active=True,
                )
                live_request = VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state="TX",
                    make="Toyota",
                    model="RAV4",
                    trim="XLE",
                    year_range="2026",
                    drivetrain="AWD",
                    msrp_cap=43000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=125,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                internal_request = VehicleRequest(
                    id=2,
                    buyer_id=2,
                    purchase_state="TX",
                    make="Codex Verification",
                    model="Synthetic",
                    trim="QA",
                    year_range="2026",
                    drivetrain="AWD",
                    msrp_cap=43000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=125,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                session.add_all(
                    [
                        live_buyer,
                        internal_buyer,
                        live_request,
                        internal_request,
                        ProductEvent(
                            event_name="vehicle_request_created",
                            buyer_id=1,
                            vehicle_request_id=1,
                            source="buyer_workspace",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                        ProductEvent(
                            event_name="public_quote_audit_started",
                            source="public_quote_audit",
                            anonymous_id="public-session",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                        ProductEvent(
                            event_name="buyer_account_created",
                            buyer_id=2,
                            entity_type="buyer",
                            entity_id="2",
                            source="buyer_auth",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                        ProductEvent(
                            event_name="quote_parsed",
                            vehicle_request_id=2,
                            source="buyer_workspace",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                        ProductEvent(
                            event_name="approval_gate_created",
                            entity_type="buyer",
                            entity_id="2",
                            source="approval_gate",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                        ProductEvent(
                            event_name="closing_audit_created",
                            entity_type="vehicle_request",
                            entity_id="2",
                            source="closing_shield",
                            created_at=utc_now() - timedelta(hours=1),
                            properties_json={},
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            response = client.get("/api/admin/product-events/summary?since_hours=24", headers=_admin_headers())
            assert response.status_code == 200
            payload = response.json()
            assert payload["total_count"] == 2
            assert payload["excluded_internal_count"] == 4
            assert payload["counts_by_event"] == {
                "public_quote_audit_started": 1,
                "vehicle_request_created": 1,
            }
            assert sum(item["count"] for item in payload["counts_by_day"]) == 2

            filtered = client.get(
                "/api/admin/product-events/summary?since_hours=24&event_name=buyer_account_created",
                headers=_admin_headers(),
            )
            assert filtered.status_code == 200
            assert filtered.json()["total_count"] == 0
            assert filtered.json()["excluded_internal_count"] == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_product_event_summary_returns_empty_shapes(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            response = client.get("/api/admin/product-events/summary?since_hours=24", headers=_admin_headers())
            assert response.status_code == 200
            payload = response.json()
            assert payload["total_count"] == 0
            assert payload["counts_by_event"] == {}
            assert payload["counts_by_day"] == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_quote_audit_records_product_events(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            response = client.post(
                "/api/public/quote-audit",
                data={
                    "raw_text": (
                        "2026 Lexus LX 600 Luxury sale price $116,950 "
                        "doc fee $225 tax $7,600 registration $225 OTD $125,000"
                    )
                },
            )
            assert response.status_code == 200
            session_id = response.json()["audit_session_id"]

            async with session_factory() as session:
                events = (
                    await session.execute(
                        select(ProductEvent)
                        .where(ProductEvent.entity_id == session_id)
                        .order_by(ProductEvent.id.asc())
                    )
                ).scalars().all()
                assert [event.event_name for event in events] == [
                    "public_quote_audit_started",
                    "public_quote_audit_completed",
                ]
                assert events[0].anonymous_id == session_id
                assert events[1].properties_json["quoted_otd_present"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_vehicle_request_creation_records_product_event(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

        try:
            async with session_factory() as session:
                session.add(Buyer(id=1, email="buyer@example.com", legal_name="Buyer Example", home_state="TX", active=True))
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            monkeypatch.setattr("services.api.main.vehicle_catalog_service.is_supported_model", supported_model)
            client = _client()
            response = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json={
                    "purchase_state": "TX",
                    "search_city": "Austin",
                    "year_range": "2026",
                    "make": "Toyota",
                    "model": "RAV4",
                    "trim": "XLE",
                    "drivetrain": "AWD",
                    "msrp_cap": 43000,
                    "target_otd": 41000,
                    "finance_mode": "cash",
                    "radius_miles": 125,
                },
            )
            assert response.status_code == 200
            request_id = response.json()["id"]

            async with session_factory() as session:
                event = (
                    await session.execute(
                        select(ProductEvent).where(ProductEvent.event_name == "vehicle_request_created")
                    )
                ).scalar_one()
                assert event.buyer_id == 1
                assert event.vehicle_request_id == request_id
                assert event.properties_json["finance_mode"] == "cash"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_audit_conversion_failure_records_privacy_safe_event(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add(Buyer(id=1, email="buyer@example.com", legal_name="Buyer Example", home_state="TX", active=True))
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            response = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json={
                    "public_audit_session_id": "pa_missing",
                    "purchase_state": "TX",
                    "search_city": "Austin",
                    "year_range": "2026",
                    "make": "Toyota",
                    "model": "RAV4",
                    "trim": "XLE",
                    "drivetrain": "AWD",
                    "msrp_cap": 43000,
                    "target_otd": 41000,
                    "finance_mode": "cash",
                    "radius_miles": 125,
                    "raw_text": "should not persist to analytics",
                },
            )
            assert response.status_code == 400

            async with session_factory() as session:
                event = (
                    await session.execute(
                        select(ProductEvent).where(ProductEvent.event_name == "public_quote_audit_conversion_failed")
                    )
                ).scalar_one()
                assert event.buyer_id == 1
                assert event.anonymous_id == "pa_missing"
                assert event.properties_json == {
                    "failure_reason": "session_not_found",
                    "duplicate_import": False,
                }
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_automation_recovery_action_records_product_event(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True)
                dealer = Dealer(
                    id=1,
                    rooftop_name="City Toyota",
                    group_name="City Auto",
                    state="TX",
                    city="Austin",
                    franchise_brand="Toyota",
                    primary_domain="citytoyota.com",
                    contact_email="sales@citytoyota.com",
                    active=True,
                )
                vehicle_request = VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state="TX",
                    make="Toyota",
                    model="4Runner",
                    trim="TRD Pro",
                    year_range="2026",
                    drivetrain="4WD",
                    msrp_cap=62000,
                    target_otd=39800,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=250,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                conversation = Conversation(
                    id=1,
                    buyer_id=1,
                    dealer_id=1,
                    vehicle_request_id=1,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                    subject_line="OTD request",
                    dealer_email="sales@citytoyota.com",
                    disclosure_version="email-v1",
                )
                message = Message(
                    id=1,
                    conversation_id=1,
                    buyer_id=1,
                    provider="stub",
                    direction=MessageDirection.OUTBOUND,
                    channel=ConversationChannel.EMAIL,
                    subject="Dealer quote request",
                    body_text="Please send your best itemized out-the-door quote.",
                    delivery_status="send_failed",
                    policy_status="pending",
                )
                session.add_all([buyer, dealer, vehicle_request, conversation, message])
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            response = client.post(
                "/api/admin/automation-health/recovery-plan",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-operator-email": "operator@otdzen.app",
                    "x-otdzen-operator-name": "Operator",
                    "x-otdzen-operator-role": "operator",
                },
                json={
                    "idempotency_key": "analytics-plan-1",
                    "action_type": "prepare_email_retry_draft",
                    "message_id": 1,
                },
            )
            assert response.status_code == 200

            async with session_factory() as session:
                event = (
                    await session.execute(
                        select(ProductEvent).where(ProductEvent.event_name == "automation_recovery_action_created")
                    )
                ).scalar_one()
                assert event.entity_type == "automation_recovery_action"
                assert event.properties_json["action_type"] == "prepare_email_retry_draft"
                assert event.properties_json["dry_run"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
