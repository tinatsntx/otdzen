import asyncio

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from packages.db.models import Buyer
from packages.schemas.core import VehicleCatalogOptionsOut
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.catalog.vehicle_catalog import vehicle_catalog_service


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
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_vehicle_catalog_service_limits_make_list_to_major_us_brands(monkeypatch):
    async def scenario():
        async def fake_fetch(_path: str) -> dict[str, object]:
            return {
                "Results": [
                    {"Make_Name": "Toyota"},
                    {"Make_Name": "ASTON MARTIN"},
                    {"Make_Name": "Honda"},
                    {"Make_Name": "Tesla"},
                ]
            }

        monkeypatch.setattr(vehicle_catalog_service, "_fetch_nhtsa_json", fake_fetch)
        payload = await vehicle_catalog_service._load_makes()

        assert payload.options == ["Honda", "Tesla", "Toyota"]
        assert payload.source == "otdzen_us_major_makes"
        assert payload.allow_custom is True

    asyncio.run(scenario())
