import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    FeeLineType,
    FinanceMode,
    GateStatus,
    MessageDirection,
    QuoteStatus,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, AuditEvent, Buyer, Conversation, Dealer, FeeLine, Message, Quote, VehicleRequest
from services.api.main import app
from services.messaging.sms_consent import SMS_OPT_IN_TEXT, SMS_OPT_IN_TEXT_VERSION


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def test_buyer_register_and_login(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")
            monkeypatch.setenv("ALLOW_PASSWORD_SIGNUP", "true")
            client = _client()

            register_response = client.post(
                "/api/auth/register",
                headers={"x-otdzen-internal-key": "topsecret"},
                json={
                    "email": "buyer@example.com",
                    "legal_name": "Deal Rescue Buyer",
                    "password": "otdzen-strategy-pass",
                    "home_state": "tx",
                },
            )
            assert register_response.status_code == 200
            assert register_response.json()["email"] == "buyer@example.com"
            assert register_response.json()["home_state"] == "TX"

            login_response = client.post(
                "/api/auth/login",
                headers={"x-otdzen-internal-key": "topsecret"},
                json={"email": "buyer@example.com", "password": "otdzen-strategy-pass"},
            )
            assert login_response.status_code == 200
            assert login_response.json()["legal_name"] == "Deal Rescue Buyer"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_create_vehicle_request_uses_buyer_home_state_and_surfaces_no_coverage(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        home_state="TX",
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            client = _client()
            response = client.post(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
                json={
                    "year_range": "2026",
                    "make": "Subaru",
                    "model": "Outback",
                    "trim": "Touring XT",
                    "drivetrain": "AWD",
                    "msrp_cap": 45000,
                    "target_otd": 43000,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                    "notes": "Need a clean quote.",
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["purchase_state"] == "TX"
            assert payload["status"] == "needs_dealer_coverage"
            assert "Automatic dealer discovery" in payload["status_note"]
            assert payload["sms_opt_in"] is False
            assert payload["sms_opt_in_text_version"] is None

            async with session_factory() as session:
                stored_request = await session.get(VehicleRequest, payload["id"])
                assert stored_request is not None
                assert stored_request.sms_opt_in is False
                assert stored_request.buyer_sms_phone is None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_create_vehicle_request_persists_checked_sms_opt_in_evidence(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        home_state="TX",
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            client = _client()
            response = client.post(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                    "x-forwarded-for": "203.0.113.10",
                    "user-agent": "pytest-sms-review/1.0",
                },
                json={
                    "year_range": "2026",
                    "make": "Subaru",
                    "model": "Outback",
                    "trim": "Touring XT",
                    "drivetrain": "AWD",
                    "msrp_cap": 45000,
                    "target_otd": 43000,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                    "buyer_sms_phone": "(214) 555-0188",
                    "sms_opt_in": True,
                    "sms_opt_in_source_path": "/app/requests/new",
                    "notes": "Need a clean quote.",
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["sms_opt_in"] is True
            assert payload["sms_opt_in_text_version"] == SMS_OPT_IN_TEXT_VERSION
            assert payload["sms_opt_in_timestamp"] is not None
            assert payload["buyer_sms_phone"] == "+12145550188"

            async with session_factory() as session:
                stored_request = await session.get(VehicleRequest, payload["id"])
                stored_buyer = await session.get(Buyer, 1)
                assert stored_request is not None
                assert stored_request.sms_opt_in is True
                assert stored_request.sms_opt_in_text_version == SMS_OPT_IN_TEXT_VERSION
                assert stored_request.sms_opt_in_text == SMS_OPT_IN_TEXT
                assert stored_request.sms_opt_in_timestamp is not None
                assert stored_request.sms_opt_in_source_path == "/app/requests/new"
                assert stored_request.sms_opt_in_ip == "203.0.113.10"
                assert stored_request.sms_opt_in_user_agent == "pytest-sms-review/1.0"
                assert stored_request.buyer_sms_phone == "+12145550188"
                assert stored_buyer is not None
                assert stored_buyer.phone == "+12145550188"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_create_vehicle_request_survives_background_sourcing_failure(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fail_sourcing(*_args, **_kwargs):
            raise RuntimeError("simulated sourcing timeout")

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        home_state="TX",
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr("services.api.main.source_dealers_for_request", fail_sourcing)
            client = _client()

            response = client.post(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
                json={
                    "year_range": "2026",
                    "make": "Subaru",
                    "model": "Outback",
                    "trim": "Touring XT",
                    "drivetrain": "AWD",
                    "msrp_cap": 45000,
                    "target_otd": 43000,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                    "notes": "Need a clean quote.",
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["id"] is not None
            assert payload["dealers_contacted"] == 0
            assert payload["auto_sent_threads"] == 0

            async with session_factory() as session:
                stored_request = await session.get(VehicleRequest, payload["id"])
                event_types = (
                    await session.execute(
                        select(AuditEvent.event_type).where(AuditEvent.entity_id == str(payload["id"]))
                    )
                ).scalars().all()

                assert stored_request is not None
                assert "vehicle_request.created" in event_types
                assert "vehicle_request.sourcing_queued" in event_types
                assert "vehicle_request.sourcing_failed" in event_types
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_create_vehicle_request_survives_response_summary_failure(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def noop_background(*_args, **_kwargs):
            return None

        async def fail_summary(*_args, **_kwargs):
            raise RuntimeError("simulated coverage serialization failure")

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        home_state="TX",
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr("services.api.main.source_created_vehicle_request_background", noop_background)
            monkeypatch.setattr("services.api.main.serialize_vehicle_request_summary", fail_summary)
            client = _client()

            response = client.post(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
                json={
                    "year_range": "2026",
                    "make": "Toyota",
                    "model": "RAV4",
                    "trim": "XLE Premium",
                    "msrp_cap": 42000,
                    "target_otd": 38000,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["id"] is not None
            assert payload["dealers_contacted"] == 0
            assert payload["auto_sent_threads"] == 0
            assert payload["status_note"] == "Request created. Dealer sourcing is queued."

            async with session_factory() as session:
                assert await session.get(VehicleRequest, payload["id"]) is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_create_vehicle_request_chat_first_surfaces_website_sourcing(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(
                            id=1,
                            email="buyer@example.com",
                            legal_name="Buyer",
                            home_state="TX",
                            active=True,
                        ),
                        Dealer(
                            id=1,
                            rooftop_name="Plano Honda",
                            group_name="North Texas Auto",
                            state="TX",
                            city="Plano",
                            franchise_brand="Honda of Plano",
                            primary_domain="planohonda.com",
                            contact_email="internet.sales@planohonda.com",
                            response_score=0.8,
                            active=True,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            client = _client()
            response = client.post(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
                json={
                    "year_range": "2026",
                    "make": "Honda",
                    "model": "Accord",
                    "trim": "Hybrid Touring",
                    "drivetrain": "FWD",
                    "msrp_cap": 43000,
                    "target_otd": 41500,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                    "search_city": "Dallas",
                    "notes": "Need a clean quote.",
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["status"] == "sourcing_candidates"
            assert payload["dealers_contacted"] == 0
            assert payload["auto_sent_threads"] == 0
            assert "checking dealer websites" in payload["status_note"]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_strategy_endpoint_returns_deterministic_thresholds(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(
                    id=1,
                    email="buyer@example.com",
                    legal_name="Buyer",
                    home_state="TX",
                    active=True,
                )
                request = VehicleRequest(
                    id=1,
                    buyer_id=1,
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
                dealer_one = Dealer(
                    id=1,
                    rooftop_name="City Toyota",
                    group_name="City Auto",
                    state="TX",
                    city="Austin",
                    franchise_brand="Toyota",
                    primary_domain="citytoyota.com",
                    contact_email="sales@citytoyota.com",
                    response_score=0.9,
                    active=True,
                )
                dealer_two = Dealer(
                    id=2,
                    rooftop_name="North Toyota",
                    group_name="North Auto",
                    state="TX",
                    city="Dallas",
                    franchise_brand="Toyota",
                    primary_domain="northtoyota.com",
                    contact_email="sales@northtoyota.com",
                    response_score=0.8,
                    active=True,
                )
                session.add_all([buyer, request, dealer_one, dealer_two])
                await session.flush()

                conversation_one = Conversation(
                    id=1,
                    buyer_id=1,
                    dealer_id=1,
                    vehicle_request_id=1,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                )
                conversation_two = Conversation(
                    id=2,
                    buyer_id=1,
                    dealer_id=2,
                    vehicle_request_id=1,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                )
                session.add_all([conversation_one, conversation_two])
                await session.flush()

                quote_one = Quote(
                    id=1,
                    conversation_id=1,
                    dealer_id=1,
                    vehicle_price=36000,
                    dealer_discount=0,
                    manufacturer_incentives=0,
                    dealer_addons_total=500,
                    doc_fee=100,
                    tax=3500,
                    registration=0,
                    other_fees_total=0,
                    out_the_door_total=40100,
                    clean_out_the_door_total=39600,
                    comparable_score=0.9,
                    parse_confidence=0.9,
                    status=QuoteStatus.VERIFIED,
                )
                quote_two = Quote(
                    id=2,
                    conversation_id=2,
                    dealer_id=2,
                    vehicle_price=37000,
                    dealer_discount=0,
                    manufacturer_incentives=0,
                    dealer_addons_total=0,
                    doc_fee=150,
                    tax=3850,
                    registration=0,
                    other_fees_total=0,
                    out_the_door_total=41000,
                    clean_out_the_door_total=41000,
                    comparable_score=0.88,
                    parse_confidence=0.91,
                    status=QuoteStatus.VERIFIED,
                )
                session.add_all([quote_one, quote_two])
                await session.flush()
                session.add_all(
                    [
                        FeeLine(
                            quote_id=1,
                            line_type=FeeLineType.ADDON,
                            label="Protection package",
                            amount=500,
                            is_mandatory=False,
                            is_suspicious=True,
                        ),
                        FeeLine(
                            quote_id=2,
                            line_type=FeeLineType.DOC,
                            label="Doc fee",
                            amount=150,
                            is_mandatory=True,
                            is_suspicious=False,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            response = client.get(
                "/api/vehicle-requests/1/strategy",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["benchmark_snapshot"]["sample_size"] == 2
            assert payload["target_otd_low"] == 39133.34
            assert payload["target_otd_high"] == 39600.0
            assert payload["strong_deal_threshold"] == 39833.33
            assert payload["walk_away_threshold"] == 41000.0
            assert payload["recommended_next_counter"] == 39250.0
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_legacy_send_cannot_create_a_separate_approval_path(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(
                    id=1,
                    email="buyer@example.com",
                    legal_name="Buyer",
                    home_state="TX",
                    active=True,
                )
                dealer = Dealer(
                    id=1,
                    rooftop_name="City Toyota",
                    group_name="City Auto",
                    state="TX",
                    city="Austin",
                    franchise_brand="Toyota",
                    primary_domain="citytoyota.com",
                    contact_email="sales@citytoyota.com",
                    response_score=0.9,
                    active=True,
                )
                request = VehicleRequest(
                    id=1,
                    buyer_id=1,
                    make="Toyota",
                    model="4Runner",
                    trim="TRD Pro",
                    year_range="2026",
                    drivetrain="4WD",
                    msrp_cap=62000,
                    target_otd=39800,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=250,
                    status=RequestStatus.COUNTER_RECOMMENDED,
                )
                conversation = Conversation(
                    id=1,
                    buyer_id=1,
                    dealer_id=1,
                    vehicle_request_id=1,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.COUNTERING,
                )
                message = Message(
                    id=1,
                    conversation_id=1,
                    direction=MessageDirection.OUTBOUND,
                    channel=ConversationChannel.EMAIL,
                    subject="Follow-up",
                    body_text="Please take a deposit and send the driver's license request.",
                )
                session.add_all([buyer, dealer, request, conversation, message])
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            response = client.post(
                "/api/messages/1/send",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
            )
            assert response.status_code == 409
            assert "buyer-approved outreach dispatcher" in response.json()["detail"]

            async with session_factory() as session:
                result = await session.execute(select(ApprovalGate))
                gates = result.scalars().all()
                assert gates == []
                message = await session.get(Message, 1)
                assert message.sent_at is None
                assert message.delivery_status == "draft"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
