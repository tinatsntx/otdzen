import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import services.api.main as api_main
from packages.db.database import Base, get_db
from packages.db.models import LaunchInterest, ProductEvent
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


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


def _payload(**overrides):
    payload = {
        "email": "Buyer@Example.com",
        "package_id": "autopilot_buy",
        "zip_or_state": "75201",
        "vehicle_year_make_model": "2026 Toyota Camry XSE",
        "timing": "This month",
        "source": "pytest",
    }
    payload.update(overrides)
    return payload


def test_launch_interest_public_route_persists_and_records_safe_event(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().post("/api/launch-interest", json=_payload())

            assert response.status_code == 200
            payload = response.json()
            assert payload["package_id"] == "autopilot_buy"
            assert payload["status"] == "recorded"
            assert payload["duplicate"] is False
            assert payload["recorded"] is True
            assert payload["no_payment_collected"] is True
            assert payload["no_subscription_started"] is True
            assert payload["no_checkout_started"] is True
            assert "No payment was collected" in payload["message"]

            async with session_factory() as session:
                interest = (await session.execute(select(LaunchInterest))).scalar_one()
                assert interest.email == "buyer@example.com"
                assert interest.normalized_email == "buyer@example.com"
                assert interest.package_id == "autopilot_buy"
                assert interest.zip_or_state == "75201"
                assert interest.vehicle_year_make_model == "2026 Toyota Camry XSE"
                assert interest.timing == "This month"

                event = (await session.execute(select(ProductEvent))).scalar_one()
                assert event.event_name == "launch_interest_submitted"
                assert event.entity_type == "launch_interest"
                assert event.entity_id == str(interest.id)
                assert event.properties_json == {
                    "package_id": "autopilot_buy",
                    "location_kind": "zip",
                    "vehicle_context_provided": True,
                    "timing_provided": True,
                    "duplicate": False,
                    "form_version": "founding-access-v1",
                }
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_is_idempotent_by_email_and_package(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            first = client.post("/api/launch-interest", json=_payload(email=" Buyer@Example.com "))
            second = client.post(
                "/api/launch-interest",
                json=_payload(
                    email="buyer@example.com",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Honda CR-V",
                    timing="60 days",
                ),
            )

            assert first.status_code == 200
            assert second.status_code == 200
            assert first.json()["id"] == second.json()["id"]
            assert second.json()["status"] == "already_recorded"
            assert second.json()["duplicate"] is True

            async with session_factory() as session:
                interests = (await session.execute(select(LaunchInterest))).scalars().all()
                assert len(interests) == 1
                assert interests[0].zip_or_state == "TX"
                assert interests[0].vehicle_year_make_model == "2026 Honda CR-V"
                assert interests[0].timing == "60 days"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_rejects_unknown_package_and_malformed_email(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            bad_package = client.post("/api/launch-interest", json=_payload(package_id="monthly_subscription"))
            bad_email = client.post("/api/launch-interest", json=_payload(email="not-an-email"))

            assert bad_package.status_code == 400
            assert bad_package.json()["detail"] == "Package is not available for founding access"
            assert bad_email.status_code == 422
            assert bad_email.json()["detail"] == "Valid email is required"

            async with session_factory() as session:
                interests = (await session.execute(select(LaunchInterest))).scalars().all()
                assert interests == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_honeypot_accepts_without_recording(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().post("/api/launch-interest", json=_payload(website="https://bot.example"))

            assert response.status_code == 200
            payload = response.json()
            assert payload["recorded"] is False
            assert payload["no_payment_collected"] is True
            assert payload["no_subscription_started"] is True

            async with session_factory() as session:
                interests = (await session.execute(select(LaunchInterest))).scalars().all()
                events = (await session.execute(select(ProductEvent))).scalars().all()
                assert interests == []
                assert events == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_product_event_failure_does_not_block_confirmation(monkeypatch):
    async def fail_record_product_event(*_args, **_kwargs):
        raise RuntimeError("analytics unavailable")

    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr(api_main, "record_product_event", fail_record_product_event)
            app.dependency_overrides[get_db] = override_db
            response = _client().post("/api/launch-interest", json=_payload())

            assert response.status_code == 200
            assert response.json()["status"] == "recorded"

            async with session_factory() as session:
                interest = (await session.execute(select(LaunchInterest))).scalar_one()
                assert interest.package_id == "autopilot_buy"
                events = (await session.execute(select(ProductEvent))).scalars().all()
                assert events == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
