import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FeeLineType, FinanceMode, QuoteStatus, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import Buyer, Conversation, Dealer, FeeLine, InventoryUnit, Quote, VehicleRequest
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.pricing.modules.identity_resolver import identity_resolver
from services.pricing.modules.state_pricing import StatePricingInput, compute_state_pricing


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def test_pricing_resolution_and_target_endpoints(monkeypatch):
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

        async def fake_fetch_vpic(_vin: str, *, model_year: int | None):
            assert model_year == 2026
            return {
                "Results": [
                    {
                        "ModelYear": "2026",
                        "Make": "Toyota",
                        "Model": "4Runner",
                        "Trim": "TRD Pro",
                        "BodyClass": "Sport Utility Vehicle (SUV)/Multi-Purpose Vehicle (MPV)",
                        "DriveType": "4WD/4-Wheel Drive/4x4",
                        "FuelTypePrimary": "Gasoline",
                        "Manufacturer": "Toyota Motor Manufacturing",
                    }
                ]
            }

        async def fake_fetch_fuel_economy_options(*, year: int, make: str, model: str):
            assert year == 2026
            assert make == "Toyota"
            assert model == "4Runner"
            return [("12345", "TRD Pro 4WD"), ("67890", "Limited 4WD")]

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
                session.add(
                    VehicleRequest(
                        id=1,
                        buyer_id=1,
                        purchase_state="TX",
                        registration_state="TX",
                        registration_county="Travis",
                        make="Toyota",
                        model="4Runner",
                        trim="TRD Pro",
                        year_range="2026",
                        drivetrain="4WD",
                        msrp_cap=62000,
                        target_otd=58000,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=150,
                        pricing_mode="buyer_defined",
                        target_mode="buyer_defined",
                        status=RequestStatus.AWAITING_QUOTES,
                    )
                )
                session.add(
                    Dealer(
                        id=1,
                        rooftop_name="Austin Toyota",
                        group_name="Austin Auto",
                        state="TX",
                        city="Austin",
                        franchise_brand="Toyota",
                        primary_domain="austintoyota.com",
                        contact_email="sales@austintoyota.com",
                        response_score=0.9,
                        active=True,
                    )
                )
                session.add(
                    InventoryUnit(
                        id=1,
                        dealer_id=1,
                        year_range="2026",
                        make="Toyota",
                        model="4Runner",
                        trim="TRD Pro",
                        drivetrain="4WD",
                        vin="JTEVB5BR4T1234567",
                        stock_number="AT-401",
                        msrp=54895,
                        advertised_price=54695,
                        listing_url="https://austintoyota.com/new/JTEVB5BR4T1234567?stock=AT-401",
                        availability_status="in_stock",
                        source="seeded_test",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setattr(identity_resolver, "_fetch_vpic", fake_fetch_vpic)
            monkeypatch.setattr(identity_resolver, "_fetch_fuel_economy_options", fake_fetch_fuel_economy_options)
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            reset_rate_limit_store()

            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            vehicle_response = client.post(
                "/api/pricing/resolve-vehicle",
                headers=headers,
                json={"vehicle_request_id": 1, "inventory_unit_id": 1},
            )
            assert vehicle_response.status_code == 200
            vehicle_payload = vehicle_response.json()
            assert vehicle_payload["identity_snapshot"]["vin"] == "JTEVB5BR4T1234567"
            assert vehicle_payload["identity_snapshot"]["confidence"] == "high"
            assert vehicle_payload["identity_snapshot"]["fueleconomy_vehicle_id"] == "12345"

            msrp_response = client.post(
                "/api/pricing/resolve-msrp",
                headers=headers,
                json={
                    "vehicle_request_id": 1,
                    "inventory_unit_id": 1,
                    "vehicle_identity_snapshot_id": vehicle_payload["identity_snapshot"]["id"],
                    "base_msrp": 52000,
                    "factory_options_total": 1500,
                    "destination_charge": 1395,
                    "displayed_dealer_msrp": 56000,
                    "dealer_addons_total": 900,
                    "source_type_hint": "oem_window_sticker",
                },
            )
            assert msrp_response.status_code == 200
            msrp_payload = msrp_response.json()
            assert msrp_payload["msrp_resolution"]["monroney_total_price"] == 54895.0
            assert msrp_payload["msrp_resolution"]["credit_program_msrp"] == 53500.0
            assert msrp_payload["msrp_resolution"]["source_type"] == "oem_window_sticker"
            assert "dealer_msrp_mismatch" in msrp_payload["msrp_resolution"]["mismatches_json"]

            target_response = client.post(
                "/api/pricing/compute-target",
                headers=headers,
                json={
                    "vehicle_request_id": 1,
                    "inventory_unit_id": 1,
                    "msrp_resolution_id": msrp_payload["msrp_resolution"]["id"],
                    "vehicle_identity_snapshot_id": vehicle_payload["identity_snapshot"]["id"],
                    "registration_state": "TX",
                    "registration_county": "Travis",
                    "dealer_doc_fee": 225,
                    "planned_discount": 1000,
                    "verified_oem_incentives_total": 500,
                    "target_mode": "provisional",
                    "pricing_mode": "provisional",
                },
            )
            assert target_response.status_code == 200
            target_payload = target_response.json()
            assert target_payload["target_price_snapshot"]["target_selling_price"] == 53395.0
            assert target_payload["target_price_snapshot"]["target_otd"] == 57048.19
            assert target_payload["state_pricing"]["state_code"] == "TX"
            assert target_payload["state_pricing"]["fees_low_total"] == 3653.19
            assert target_payload["state_pricing"]["fees_high_total"] == 3653.19

            price_plan_response = client.get("/api/vehicle-requests/1/price-plan", headers=headers)
            assert price_plan_response.status_code == 200
            price_plan_payload = price_plan_response.json()
            assert price_plan_payload["vehicle_request_id"] == 1
            assert price_plan_payload["vehicle_identity_snapshot"]["vin"] == "JTEVB5BR4T1234567"
            assert price_plan_payload["msrp_resolution"]["source_type"] in {"trim_estimate", "oem_window_sticker"}
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_recompute_quote_target_updates_quote_comparability(monkeypatch):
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

        async def fake_fetch_vpic(_vin: str, *, model_year: int | None):
            return {
                "Results": [
                    {
                        "ModelYear": "2026",
                        "Make": "Honda",
                        "Model": "CR-V",
                        "Trim": "Sport Touring",
                        "BodyClass": "Sport Utility Vehicle (SUV)/Multi-Purpose Vehicle (MPV)",
                        "DriveType": "AWD/All-Wheel Drive",
                        "FuelTypePrimary": "Gasoline",
                        "Manufacturer": "Honda",
                    }
                ]
            }

        async def fake_fetch_fuel_economy_options(*, year: int, make: str, model: str):
            return [("22222", "Sport Touring AWD")]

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
                session.add(
                    VehicleRequest(
                        id=1,
                        buyer_id=1,
                        purchase_state="TX",
                        registration_state="TX",
                        registration_county="Travis",
                        make="Honda",
                        model="CR-V",
                        trim="Sport Touring",
                        year_range="2026",
                        drivetrain="AWD",
                        msrp_cap=42000,
                        target_otd=41000,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=100,
                        status=RequestStatus.AWAITING_QUOTES,
                    )
                )
                session.add(
                    Dealer(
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
                )
                session.add(
                    InventoryUnit(
                        id=1,
                        dealer_id=1,
                        year_range="2026",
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
                session.add(
                    Conversation(
                        id=1,
                        buyer_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        channel=ConversationChannel.EMAIL,
                        state=ConversationState.AWAITING_DEALER,
                    )
                )
                session.add(
                    Quote(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        inventory_unit_id=1,
                        vehicle_price=38250,
                        dealer_discount=0,
                        manufacturer_incentives=1000,
                        conditional_rebates_total=750,
                        dealer_addons_total=499,
                        doc_fee=225,
                        tax=2500,
                        registration=400,
                        other_fees_total=125,
                        out_the_door_total=41999,
                        clean_out_the_door_total=41500,
                        comparable_score=0.82,
                        parse_confidence=0.9,
                        status=QuoteStatus.VERIFIED,
                    )
                )
                await session.flush()
                session.add(
                    FeeLine(
                        quote_id=1,
                        line_type=FeeLineType.ADDON,
                        label="Protection Package",
                        amount=499,
                        is_mandatory=False,
                        is_suspicious=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setattr(identity_resolver, "_fetch_vpic", fake_fetch_vpic)
            monkeypatch.setattr(identity_resolver, "_fetch_fuel_economy_options", fake_fetch_fuel_economy_options)
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            reset_rate_limit_store()

            client = _client()
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            response = client.post("/api/quotes/1/recompute-target", headers=headers)
            assert response.status_code == 200
            payload = response.json()
            assert payload["comparability_status"] == "provisional"
            assert "low_confidence_msrp" in payload["reason_codes"]
            assert "conditional_rebates_present" in payload["reason_codes"]
            assert payload["clean_selling_price"] == 36751.0
            assert payload["target_price_snapshot"]["target_mode"] == "quote_evidence_driven"

            async with session_factory() as session:
                quote = await session.get(Quote, 1)
                assert quote is not None
                assert quote.comparability_status == "provisional"
                assert quote.target_price_snapshot_id is not None
                assert quote.vehicle_identity_snapshot_id is not None
                assert quote.source_ranked_msrp_resolution_id is not None
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_florida_state_pricing_returns_bounded_range_when_inputs_are_missing():
    pricing = compute_state_pricing(
        StatePricingInput(
            state_code="FL",
            taxable_base_cents=4500000,
            dealer_doc_fee_cents=15000,
        )
    )

    assert pricing.fees_low_total_cents is not None
    assert pricing.fees_high_total_cents is not None
    assert pricing.fees_high_total_cents > pricing.fees_low_total_cents
    assert "local_tax_rate" in pricing.missing_inputs
    assert "is_initial_registration" in pricing.missing_inputs
    assert "vehicle_weight_lbs" in pricing.missing_inputs

