import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import Buyer, Conversation, Dealer, InventoryUnit, Message, VehicleRequest
from packages.schemas.core import VehicleCatalogOptionsOut, VehiclePricingGuidanceOut
import services.api.main as api_main
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.catalog.vehicle_catalog import vehicle_catalog_service
from services.pricing.intake_guidance import intake_pricing_guidance_service


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def test_buyer_auth_rate_limit_blocks_after_configured_threshold(monkeypatch):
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
            monkeypatch.setenv("OTDZEN_AUTH_WRITE_RATE_LIMIT", "2")
            monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")
            reset_rate_limit_store()

            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-forwarded-for": "198.51.100.20",
            }

            first = client.post(
                "/api/auth/login",
                headers=headers,
                json={"email": "buyer@example.com", "password": "wrong-password"},
            )
            assert first.status_code == 401

            second = client.post(
                "/api/auth/login",
                headers=headers,
                json={"email": "buyer@example.com", "password": "wrong-password"},
            )
            assert second.status_code == 401

            blocked = client.post(
                "/api/auth/login",
                headers=headers,
                json={"email": "buyer@example.com", "password": "wrong-password"},
            )
            assert blocked.status_code == 429
            assert blocked.headers["Retry-After"]
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_vehicle_catalog_endpoints_return_typed_options(monkeypatch):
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

        async def fake_list_makes() -> VehicleCatalogOptionsOut:
            return VehicleCatalogOptionsOut(options=["Honda", "Toyota"], source="nhtsa_vpic", allow_custom=False)

        async def fake_list_models(*, make: str, year: str) -> VehicleCatalogOptionsOut:
            assert make == "Toyota"
            assert year == "2026"
            return VehicleCatalogOptionsOut(options=["4Runner", "Tacoma"], source="nhtsa_vpic", allow_custom=False)

        async def fake_list_trims(*, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
            assert make == "Toyota"
            assert model == "4Runner"
            assert year == "2026"
            return VehicleCatalogOptionsOut(
                options=["TRD Off-Road", "TRD Pro"],
                source="openai_trim_suggestions",
                allow_custom=True,
            )

        async def fake_get_guidance(
            *,
            purchase_state: str,
            year: str,
            make: str,
            model: str,
            trim: str,
            radius_miles: int,
            finance_mode,
        ) -> VehiclePricingGuidanceOut:
            assert purchase_state == "TX"
            assert make == "Toyota"
            assert model == "4Runner"
            assert trim == "TRD Pro"
            assert year == "2026"
            assert radius_miles == 100
            assert finance_mode.value == "cash"
            return VehiclePricingGuidanceOut(
                resolved_trim="4Runner TRD Pro",
                suggested_msrp_cap=58250,
                suggested_target_otd=55600,
                confidence="medium",
                source="openai_web_search",
                rationale=["Current listings cluster near MSRP."],
                sources=[{"title": "Toyota", "url": "https://example.com/toyota"}],
            )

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
            monkeypatch.setattr(vehicle_catalog_service, "list_makes", fake_list_makes)
            monkeypatch.setattr(vehicle_catalog_service, "list_models", fake_list_models)
            monkeypatch.setattr(vehicle_catalog_service, "list_trims", fake_list_trims)
            monkeypatch.setattr(intake_pricing_guidance_service, "get_guidance", fake_get_guidance)

            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            makes_response = client.get("/api/vehicle-catalog/makes", headers=headers)
            assert makes_response.status_code == 200
            assert makes_response.json() == {
                "options": ["Honda", "Toyota"],
                "source": "nhtsa_vpic",
                "allow_custom": False,
            }

            models_response = client.get(
                "/api/vehicle-catalog/models?make=Toyota&year=2026",
                headers=headers,
            )
            assert models_response.status_code == 200
            assert models_response.json()["options"] == ["4Runner", "Tacoma"]

            trims_response = client.get(
                "/api/vehicle-catalog/trims?make=Toyota&model=4Runner&year=2026",
                headers=headers,
            )
            assert trims_response.status_code == 200
            assert trims_response.json() == {
                "options": ["TRD Off-Road", "TRD Pro"],
                "source": "openai_trim_suggestions",
                "allow_custom": True,
            }

            guidance_response = client.get(
                "/api/vehicle-catalog/pricing-guidance?purchase_state=TX&make=Toyota&model=4Runner&trim=TRD%20Pro&year=2026&radius_miles=100&finance_mode=cash",
                headers=headers,
            )
            assert guidance_response.status_code == 200
            assert guidance_response.json() == {
                "resolved_trim": "4Runner TRD Pro",
                "suggested_msrp_cap": 58250.0,
                "suggested_target_otd": 55600.0,
                "confidence": "medium",
                "source": "openai_web_search",
                "rationale": ["Current listings cluster near MSRP."],
                "sources": [{"title": "Toyota", "url": "https://example.com/toyota"}],
                "researched_at": None,
            }
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_vehicle_catalog_service_limits_make_list_to_major_us_brands(monkeypatch):
    async def scenario():
        requested_paths: list[str] = []

        async def fake_fetch(_path: str) -> dict[str, object]:
            requested_paths.append(_path)
            payloads = {
                "GetMakesForVehicleType/car": {
                    "Results": [
                        {"MakeName": "Toyota"},
                        {"MakeName": "ASTON MARTIN"},
                        {"MakeName": "Honda"},
                    ]
                },
                "GetMakesForVehicleType/truck": {
                    "Results": [
                        {"MakeName": "TESLA"},
                        {"MakeName": "RAM"},
                    ]
                },
                "GetMakesForVehicleType/mpv": {
                    "Results": [
                        {"MakeName": "Honda"},
                    ]
                },
            }
            return payloads[_path]

        monkeypatch.setattr(vehicle_catalog_service, "_fetch_nhtsa_json", fake_fetch)
        payload = await vehicle_catalog_service._load_makes()

        assert requested_paths == [
            "GetMakesForVehicleType/car",
            "GetMakesForVehicleType/truck",
            "GetMakesForVehicleType/mpv",
        ]
        assert payload.options == ["Honda", "Ram", "Tesla", "Toyota"]
        assert payload.source == "otdzen_us_major_makes"
        assert payload.allow_custom is True

    asyncio.run(scenario())


def test_request_coverage_endpoint_returns_inventory_and_outreach_status(monkeypatch):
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

        original_build_request_dealer_coverage = api_main.build_request_dealer_coverage

        async def wrapped_build_request_dealer_coverage(request, db, *, refresh_inventory: bool):
            assert refresh_inventory is False
            return await original_build_request_dealer_coverage(request, db, refresh_inventory=refresh_inventory)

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
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="CR-V",
                    trim="Sport Touring",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=42000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                dealer = Dealer(
                    id=1,
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.8,
                    active=True,
                )
                out_of_area_dealer = Dealer(
                    id=2,
                    rooftop_name="Houston Honda",
                    group_name="Houston Auto",
                    state="TX",
                    city="Houston",
                    franchise_brand="Honda",
                    primary_domain="houstonhonda.com",
                    contact_email="sales@houstonhonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer, out_of_area_dealer])
                await session.flush()
                session.add(
                    InventoryUnit(
                        dealer_id=dealer.id,
                        year_range="2025",
                        make="Honda",
                        model="CR-V",
                        trim="Sport Touring",
                        drivetrain="AWD",
                        vin="2HKRS6H90SH123456",
                        stock_number="PH-101",
                        msrp=39895,
                        advertised_price=39495,
                        listing_url="https://planohonda.com/new/2HKRS6H90SH123456",
                        availability_status="in_stock",
                        source="seeded_test",
                    )
                )
                conversation = Conversation(
                    buyer_id=buyer.id,
                    dealer_id=dealer.id,
                    vehicle_request_id=request.id,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                    last_message_at=utc_now(),
                )
                session.add(conversation)
                await session.flush()
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Inquiry: 2025 Honda CR-V VIN 2HKRS6H90SH123456",
                        body_text="Please quote this in-stock unit.",
                        to_address=dealer.contact_email,
                        sent_at=utc_now(),
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setattr(api_main, "build_request_dealer_coverage", wrapped_build_request_dealer_coverage)
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            reset_rate_limit_store()
            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            response = client.get("/api/vehicle-requests/1/coverage", headers=headers)

            assert response.status_code == 200
            payload = response.json()
            assert payload["purchase_state"] == "TX"
            assert payload["in_search_area_dealers"] == 1
            assert payload["dealers_contacted"] == 1
            assert payload["total_matching_dealers"] == 1
            assert len(payload["dealers"]) == 1
            assert payload["dealers"][0]["dealer"]["rooftop_name"] == "Plano Honda"
            assert payload["dealers"][0]["inventory_match_count"] == 1
            assert payload["dealers"][0]["inventory_units"][0]["vin"] == "2HKRS6H90SH123456"
            assert payload["dealers"][0]["outreach_status"] == "awaiting_reply"
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_vehicle_request_summary_flags_retry_when_dealer_coverage_appears_later(monkeypatch):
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
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            search_city="Dallas",
                            make="Honda",
                            model="Accord",
                            trim="Hybrid Touring",
                            year_range="2026",
                            drivetrain="FWD",
                            msrp_cap=43000,
                            target_otd=41500,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.NO_DEALER_COVERAGE,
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
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            reset_rate_limit_store()
            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            response = client.get("/api/vehicle-requests/1", headers=headers)

            assert response.status_code == 200
            payload = response.json()
            assert payload["status"] == "sourcing_candidates"
            assert payload["dealers_contacted"] == 0
            assert payload["retry_sourcing_available"] is True
            assert "Retry dealer sourcing" in payload["status_note"]
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_create_dealer_bootstraps_existing_matching_requests(monkeypatch):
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
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            make="Honda",
                            model="Accord",
                            trim="Hybrid Touring",
                            year_range="2026",
                            drivetrain="FWD",
                            msrp_cap=43000,
                            target_otd=41500,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.NO_DEALER_COVERAGE,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            reset_rate_limit_store()
            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-operator-email": "admin@example.com",
                "x-otdzen-operator-name": "Admin",
                "x-otdzen-operator-role": "admin",
            }

            response = client.post(
                "/api/dealers",
                headers=headers,
                json={
                    "rooftop_name": "Plano Honda",
                    "group_name": "North Texas Auto",
                    "state": "TX",
                    "city": "Plano",
                    "franchise_brand": "Honda of Plano",
                    "primary_domain": "planohonda.com",
                    "contact_name": "Internet Sales",
                    "contact_email": "internet.sales@planohonda.com",
                    "response_score": 0.8,
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["replayed_request_ids"] == [1]
            assert payload["bootstrapped_conversations"] == 1

            async with session_factory() as session:
                request = await session.get(VehicleRequest, 1)
                conversation_result = await session.execute(select(Conversation))
                message_result = await session.execute(select(Message))

                assert request is not None
                assert request.status == RequestStatus.AWAITING_QUOTES
                assert len(conversation_result.scalars().all()) == 1
                assert len(message_result.scalars().all()) == 1
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_search_area_update_endpoint_retries_request_bootstrap(monkeypatch):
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
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            make="Honda",
                            model="Accord",
                            trim="Hybrid Touring",
                            year_range="2026",
                            drivetrain="FWD",
                            msrp_cap=43000,
                            target_otd=41500,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.NO_DEALER_COVERAGE,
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
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            reset_rate_limit_store()
            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            response = client.post(
                "/api/vehicle-requests/1/search-area",
                headers=headers,
                json={"purchase_state": "TX", "search_city": "Plano", "radius_miles": 150},
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["bootstrapped_count"] == 1
            assert payload["dealers_contacted"] == 1
            assert payload["search_city"] == "Plano"

            async with session_factory() as session:
                request = await session.get(VehicleRequest, 1)
                conversation_result = await session.execute(select(Conversation))
                assert request is not None
                assert request.search_city == "Plano"
                assert len(conversation_result.scalars().all()) == 1
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_bootstrap_endpoint_returns_sent_count(monkeypatch):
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

        async def fake_auto_send(_db, _request, *, request_id: int) -> int:
            assert request_id == 1
            return 1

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
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            make="Honda",
                            model="Accord",
                            trim="Hybrid Touring",
                            year_range="2026",
                            drivetrain="FWD",
                            msrp_cap=43000,
                            target_otd=41500,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.NO_DEALER_COVERAGE,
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
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setattr(api_main, "auto_send_bootstrapped_messages", fake_auto_send)
            reset_rate_limit_store()
            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            response = client.post("/api/conversations/bootstrap?request_id=1", headers=headers)

            assert response.status_code == 200
            payload = response.json()
            assert payload["bootstrapped_count"] == 1
            assert payload["sent_count"] == 1
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_pricing_guidance_source_extraction_tolerates_missing_web_search_action():
    response = SimpleNamespace(
        output=[
            SimpleNamespace(type="web_search_call", action=None),
            SimpleNamespace(
                type="message",
                content=[
                    SimpleNamespace(
                        type="output_text",
                        annotations=[
                            SimpleNamespace(
                                type="url_citation",
                                title="Lexus",
                                url="https://www.lexus.com/rx",
                            )
                        ],
                    )
                ],
            ),
        ]
    )

    sources = asyncio.run(intake_pricing_guidance_service._extract_sources(response))

    assert len(sources) == 1
    assert sources[0].title == "Lexus"
    assert sources[0].url == "https://www.lexus.com/rx"
