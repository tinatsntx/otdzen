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
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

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
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

        first = await service.list_trims(make="Lexus", model="ES", year="2026")
        second = await service.list_trims(make="Lexus", model="ES", year="2026")

        assert calls == 2
        assert first.options == []
        assert second.options == ["ES 250", "ES 350"]

    asyncio.run(scenario())


def test_vehicle_catalog_service_uses_official_trim_override_for_2026_lexus_lx():
    async def scenario():
        service = VehicleCatalogService()

        result = await service.list_trims(make="Lexus", model="LX", year="2026")

        assert result.source == "official_trim_override"
        assert result.allow_custom is False
        assert "LX 600 Luxury" in result.options
        assert "LX 700h Ultra Luxury" in result.options

    asyncio.run(scenario())


def test_vehicle_catalog_service_falls_back_to_ai_model_suggestions(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()

        async def fake_fetch_nhtsa_json(path: str) -> dict[str, object]:
            assert path == "GetModelsForMakeYear/make/Ford/modelyear/2026"
            return {"Results": []}

        async def fake_generate_model_suggestions(*, make: str, year: str) -> list[str]:
            assert make == "Ford"
            assert year == "2026"
            return ["Bronco", "Explorer", "Maverick"]

        monkeypatch.setattr(service, "_fetch_nhtsa_json", fake_fetch_nhtsa_json)
        monkeypatch.setattr(service, "_fetch_fuel_economy_menu", lambda *args, **kwargs: asyncio.sleep(0, result=[]))
        monkeypatch.setattr(service, "_generate_model_suggestions", fake_generate_model_suggestions)

        result = await service.list_models(make="Ford", year="2026")

        assert result.options == ["Bronco", "Explorer", "Maverick"]
        assert result.source == "openai_model_suggestions"
        assert result.allow_custom is False

    asyncio.run(scenario())


def test_vehicle_catalog_service_does_not_cache_empty_model_results(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        calls = 0

        async def fake_load_models(*, make: str, year: str) -> VehicleCatalogOptionsOut:
            nonlocal calls
            calls += 1
            if calls == 1:
                return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)
            return VehicleCatalogOptionsOut(
                options=["Bronco", "Explorer"],
                source="openai_model_suggestions",
                allow_custom=True,
            )

        monkeypatch.setattr(service, "_load_models", fake_load_models)

        first = await service.list_models(make="Ford", year="2026")
        second = await service.list_models(make="Ford", year="2026")

        assert calls == 2
        assert first.options == []
        assert second.options == ["Bronco", "Explorer"]

    asyncio.run(scenario())


def test_vehicle_catalog_service_filters_stale_models_against_official_catalog(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()

        async def fake_fetch_nhtsa_json(path: str) -> dict[str, object]:
            assert path == "GetModelsForMakeYear/make/Chevrolet/modelyear/2026"
            return {
                "Results": [
                    {"Make_Name": "CHEVROLET", "Model_Name": "Malibu"},
                    {"Make_Name": "CHEVROLET", "Model_Name": "Trax"},
                    {"Make_Name": "CHEVROLET", "Model_Name": "Traverse"},
                ]
            }

        async def fake_fetch_fuel_economy_menu(menu_name: str, **params: str) -> list[str]:
            assert menu_name == "model"
            assert params == {"make": "Chevrolet", "year": "2026"}
            return ["Trax", "Traverse FWD", "Traverse AWD"]

        monkeypatch.setattr(service, "_fetch_nhtsa_json", fake_fetch_nhtsa_json)
        monkeypatch.setattr(service, "_fetch_fuel_economy_menu", fake_fetch_fuel_economy_menu)

        result = await service.list_models(make="Chevrolet", year="2026")

        assert result.options == ["Traverse", "Trax"]
        assert result.source == "epa_fueleconomy+nhtsa_vpic"
        assert result.allow_custom is False

    asyncio.run(scenario())


def test_vehicle_catalog_service_rejects_unsupported_model_when_official_catalog_exists(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()

        async def fake_fetch_fuel_economy_menu(menu_name: str, **params: str) -> list[str]:
            assert menu_name == "model"
            assert params == {"make": "Chevrolet", "year": "2026"}
            return ["Trax", "Traverse FWD", "Traverse AWD"]

        monkeypatch.setattr(service, "_fetch_fuel_economy_menu", fake_fetch_fuel_economy_menu)

        assert await service.is_supported_model(make="Chevrolet", model="Trax", year="2026") is True
        assert await service.is_supported_model(make="Chevrolet", model="Malibu", year="2026") is False

    asyncio.run(scenario())
