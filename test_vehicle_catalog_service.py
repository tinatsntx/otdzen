import asyncio

from packages.schemas.core import VehicleCatalogOptionsOut
from services.catalog.vehicle_catalog import VehicleCatalogService


def test_vehicle_catalog_service_caches_non_empty_trim_results(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        calls = 0

        async def fake_load_trim_suggestions(*, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
            nonlocal calls
            calls += 1
            assert make == "Lexus"
            assert model == "ES"
            assert year == "2026"
            return VehicleCatalogOptionsOut(
                options=["ES 250", "ES 350"],
                source="openai_trim_suggestions",
                allow_custom=True,
            )

        monkeypatch.setattr(service, "_load_trim_suggestions", fake_load_trim_suggestions)

        first = await service.list_trims(make="Lexus", model="ES", year="2026")
        second = await service.list_trims(make="Lexus", model="ES", year="2026")

        assert calls == 1
        assert first.options == ["ES 250", "ES 350"]
        assert second.options == ["ES 250", "ES 350"]

    asyncio.run(scenario())


def test_vehicle_catalog_service_does_not_cache_empty_trim_results(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        calls = 0

        async def fake_load_trim_suggestions(*, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
            nonlocal calls
            calls += 1
            if calls == 1:
                return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)
            return VehicleCatalogOptionsOut(
                options=["ES 250", "ES 350"],
                source="openai_trim_suggestions",
                allow_custom=True,
            )

        monkeypatch.setattr(service, "_load_trim_suggestions", fake_load_trim_suggestions)

        first = await service.list_trims(make="Lexus", model="ES", year="2026")
        second = await service.list_trims(make="Lexus", model="ES", year="2026")

        assert calls == 2
        assert first.options == []
        assert second.options == ["ES 250", "ES 350"]

    asyncio.run(scenario())
