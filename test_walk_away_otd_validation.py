import asyncio
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    FinanceMode,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.db.models import (
    Buyer,
    VehicleRequest,
)
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int = 1, email: str | None = None) -> dict[str, str]:
    buyer_email = email or f"buyer{buyer_id}@example.com"
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": buyer_email,
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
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


def test_create_and_patch_walk_away_otd_validation(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer1@example.com",
                        legal_name="Buyer One",
                        home_state="TX",
                        active=True,
                        subscription_tier="pro",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            client = _client()

            # 1. create request accepts valid walk_away_otd (walk_away_otd >= target_otd)
            body_valid = {
                "purchase_state": "TX",
                "search_city": "Austin",
                "year_range": "2026",
                "make": "Toyota",
                "model": "RAV4",
                "trim": "XLE",
                "drivetrain": "AWD",
                "msrp_cap": 43000,
                "target_otd": 41000,
                "walk_away_otd": 42000,
                "finance_mode": "undecided",
                "radius_miles": 125,
            }
            created_valid = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(1),
                json=body_valid,
            )
            assert created_valid.status_code == 200
            payload_valid = created_valid.json()
            assert payload_valid["walk_away_otd"] == 42000
            valid_request_id = payload_valid["id"]

            # 2. create request rejects walk_away_otd below target_otd
            body_invalid = body_valid.copy()
            body_invalid["walk_away_otd"] = 40000  # < target_otd of 41000
            created_invalid = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(1),
                json=body_invalid,
            )
            # Pydantic validation failure results in 422 Unprocessable Entity
            assert created_invalid.status_code == 422

            # 3. patch request rejects walk_away_otd below target_otd
            patch_invalid_walk_away = {"walk_away_otd": 39000}
            patched_invalid = client.patch(
                f"/api/vehicle-requests/{valid_request_id}",
                headers=_buyer_headers(1),
                json=patch_invalid_walk_away,
            )
            assert patched_invalid.status_code in {400, 422}

            # 4. patch request rejects target_otd above existing walk_away_otd
            patch_invalid_target = {"target_otd": 43000}  # existing walk_away is 42000
            patched_invalid_target_resp = client.patch(
                f"/api/vehicle-requests/{valid_request_id}",
                headers=_buyer_headers(1),
                json=patch_invalid_target,
            )
            assert patched_invalid_target_resp.status_code in {400, 422}

            # 5. patching target/walk-away updates Autopilot readiness
            # Let's create a request without walk_away_otd (None)
            body_no_walkaway = body_valid.copy()
            body_no_walkaway["walk_away_otd"] = None
            created_no_walkaway = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(1),
                json=body_no_walkaway,
            )
            assert created_no_walkaway.status_code == 200
            no_walkaway_id = created_no_walkaway.json()["id"]

            # Autopilot readiness checklist should show walkaway_otd as missing
            readiness_before = client.get(
                f"/api/vehicle-requests/{no_walkaway_id}/autopilot-readiness",
                headers=_buyer_headers(1),
            )
            assert readiness_before.status_code == 200
            checklist_before = readiness_before.json()["checklist"]
            walkaway_item_before = next(item for item in checklist_before if item["key"] == "walkaway_otd")
            assert walkaway_item_before["status"] == "missing"

            # Patch a valid walk_away_otd
            patch_valid = {"walk_away_otd": 42000}
            patched_valid = client.patch(
                f"/api/vehicle-requests/{no_walkaway_id}",
                headers=_buyer_headers(1),
                json=patch_valid,
            )
            assert patched_valid.status_code == 200

            # Autopilot readiness checklist should now show walkaway_otd as complete
            readiness_after = client.get(
                f"/api/vehicle-requests/{no_walkaway_id}/autopilot-readiness",
                headers=_buyer_headers(1),
            )
            assert readiness_after.status_code == 200
            checklist_after = readiness_after.json()["checklist"]
            walkaway_item_after = next(item for item in checklist_after if item["key"] == "walkaway_otd")
            assert walkaway_item_after["status"] == "complete"

        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
