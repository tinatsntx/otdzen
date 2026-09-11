"""Minimal-intake coverage: a request must create with year/make/model only,
with pricing guidance supplying provisional targets when available."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from packages.db.models import Buyer
from packages.schemas.core import VehiclePricingGuidanceOut
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer",
    }


def _run(monkeypatch, scenario, *, guidance=None):
    async def runner():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

        async def fake_guidance(**_kwargs):
            return guidance or VehiclePricingGuidanceOut(source="manual_only")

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
            monkeypatch.setattr(
                "services.api.main.vehicle_catalog_service.is_supported_model",
                supported_model,
            )
            monkeypatch.setattr(
                "services.api.main.intake_pricing_guidance_service.get_guidance",
                fake_guidance,
            )
            scenario()
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(runner())


def test_request_creates_with_three_fields_and_guidance_defaults(monkeypatch):
    guidance = VehiclePricingGuidanceOut(
        source="live_research",
        resolved_trim="XLE",
        suggested_msrp_cap=45000,
        suggested_target_otd=42500,
        confidence="medium",
    )

    def scenario():
        response = _client().post(
            "/api/vehicle-requests",
            headers=_buyer_headers(),
            json={"year_range": "2026", "make": "Toyota", "model": "RAV4"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["purchase_state"] == "TX"
        assert payload["trim"] == "XLE"
        assert payload["msrp_cap"] == 45000
        assert payload["target_otd"] == 42500
        assert payload["finance_mode"] == "cash"
        assert payload["radius_miles"] == 100
        assert payload["pricing_mode"] == "provisional"
        assert payload["target_mode"] == "provisional"

    _run(monkeypatch, scenario, guidance=guidance)


def test_request_creates_with_three_fields_when_guidance_unavailable(monkeypatch):
    def scenario():
        response = _client().post(
            "/api/vehicle-requests",
            headers=_buyer_headers(),
            json={"year_range": "2026", "make": "Toyota", "model": "RAV4"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["trim"] == "Base"
        assert payload["msrp_cap"] is None
        assert payload["target_otd"] is None
        assert payload["pricing_mode"] == "provisional"

    _run(monkeypatch, scenario)


def test_buyer_defined_pricing_stays_buyer_defined(monkeypatch):
    guidance_calls: list[dict] = []

    async def fake_guidance(**kwargs):
        guidance_calls.append(kwargs)
        return VehiclePricingGuidanceOut(source="live_research")

    def scenario():
        response = _client().post(
            "/api/vehicle-requests",
            headers=_buyer_headers(),
            json={
                "year_range": "2026",
                "make": "Toyota",
                "model": "RAV4",
                "trim": "Limited",
                "msrp_cap": 48000,
                "target_otd": 45000,
                "walk_away_otd": 47000,
                "finance_mode": "finance",
                "radius_miles": 150,
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["pricing_mode"] == "buyer_defined"
        assert payload["target_mode"] == "buyer_defined"
        assert payload["msrp_cap"] == 48000
        assert payload["finance_mode"] == "finance"
        assert payload["radius_miles"] == 150

    async def runner():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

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
            monkeypatch.setattr(
                "services.api.main.vehicle_catalog_service.is_supported_model",
                supported_model,
            )
            monkeypatch.setattr(
                "services.api.main.intake_pricing_guidance_service.get_guidance",
                fake_guidance,
            )
            scenario()
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(runner())
    # Full buyer-defined submissions skip the guidance call entirely.
    assert guidance_calls == []


def test_intake_page_autosaves_draft_and_relaxes_required_fields() -> None:
    page = (
        Path("apps/web/src/app/app/requests/new/page.tsx").read_text(encoding="utf-8")
    )
    assert 'REQUEST_DRAFT_STORAGE_KEY = "otdzen:new-request-draft"' in page
    assert "localStorage.setItem(REQUEST_DRAFT_STORAGE_KEY" in page
    assert "localStorage.getItem(REQUEST_DRAFT_STORAGE_KEY" in page
    assert "localStorage.removeItem(REQUEST_DRAFT_STORAGE_KEY" in page
    assert "Draft restored." in page
    # Required fields are limited to year/make/model; pricing fields must not
    # carry a required attribute.
    assert 'required type="number" name="msrp_cap"' not in page
    assert 'required type="number" name="target_otd"' not in page
    assert 'nextErrors.trim' not in page
    assert 'nextErrors.msrp_cap' not in page
    assert 'nextErrors.target_otd' not in page
