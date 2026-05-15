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


def test_vehicle_catalog_service_uses_official_trim_override_for_2026_toyota_rav4(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

        result = await service.list_trims(make="Toyota", model="RAV4", year="2026")

        assert result.source == "official_trim_override"
        assert result.allow_custom is False
        assert result.options == [
            "LE",
            "SE",
            "XLE Premium",
            "Woodland",
            "XSE",
            "Limited",
            "GR SPORT",
        ]

    asyncio.run(scenario())


def test_vehicle_catalog_service_uses_official_color_override_for_2026_toyota_rav4(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

        result = await service.list_exterior_colors(make="Toyota", model="RAV4", year="2026")

        assert result.source == "official_color_override"
        assert result.allow_custom is True
        assert "Wind Chill Pearl" in result.options
        assert "Storm Cloud/Black" in result.options
        assert "Urban Rock" in result.options

    asyncio.run(scenario())


def test_vehicle_catalog_service_does_not_cache_empty_color_results(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        calls = 0

        async def fake_load_exterior_color_suggestions(*, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
            nonlocal calls
            calls += 1
            if calls == 1:
                return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)
            return VehicleCatalogOptionsOut(
                options=["Crystal Black Pearl", "Meteorite Gray Metallic"],
                source="openai_color_suggestions",
                allow_custom=True,
            )

        monkeypatch.setattr(service, "_load_exterior_color_suggestions", fake_load_exterior_color_suggestions)
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

        first = await service.list_exterior_colors(make="Honda", model="Pilot", year="2026")
        second = await service.list_exterior_colors(make="Honda", model="Pilot", year="2026")

        assert calls == 2
        assert first.options == []
        assert second.options == ["Crystal Black Pearl", "Meteorite Gray Metallic"]

    asyncio.run(scenario())


def test_vehicle_catalog_service_filters_powertrain_only_options_before_ai_fallback(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

        async def fake_fetch_fuel_economy_menu(menu_name: str, **params: str) -> list[str]:
            assert menu_name == "options"
            assert params == {"make": "Toyota", "model": "Example", "year": "2026"}
            return [
                "Auto (AV-S6), 4 cyl, 2.5 L",
                "Auto (variable gear ratios), 4 cyl, 1.5 L, Turbo",
                "Man 6-spd, 8 cyl, 5.0 L",
                "AWD",
                "235/60R18",
            ]

        async def fake_generate_trim_suggestions(*, make: str, model: str, year: str) -> list[str]:
            assert make == "Toyota"
            assert model == "Example"
            assert year == "2026"
            return ["LE", "XLE Premium"]

        monkeypatch.setattr(service, "_fetch_fuel_economy_menu", fake_fetch_fuel_economy_menu)
        monkeypatch.setattr(service, "_generate_trim_suggestions", fake_generate_trim_suggestions)

        result = await service.list_trims(make="Toyota", model="Example", year="2026")

        assert result.options == ["LE", "XLE Premium"]
        assert result.source == "openai_trim_suggestions"
        assert result.allow_custom is True

    asyncio.run(scenario())


def test_vehicle_catalog_service_keeps_trim_like_catalog_options_after_filtering(monkeypatch):
    async def scenario():
        service = VehicleCatalogService()
        monkeypatch.setattr(service, "is_supported_model", lambda **_: asyncio.sleep(0, result=True))

        async def fake_fetch_fuel_economy_menu(menu_name: str, **params: str) -> list[str]:
            assert menu_name == "options"
            assert params == {"make": "Honda", "model": "Pilot", "year": "2026"}
            return [
                "AWD",
                "Auto 10-spd, 6 cyl, 3.5 L",
                "Touring",
                "TrailSport AWD",
                "Black Edition",
            ]

        async def fail_generate_trim_suggestions(*, make: str, model: str, year: str) -> list[str]:
            raise AssertionError("AI fallback should not run when trim-like official options remain")

        monkeypatch.setattr(service, "_fetch_fuel_economy_menu", fake_fetch_fuel_economy_menu)
        monkeypatch.setattr(service, "_generate_trim_suggestions", fail_generate_trim_suggestions)

        result = await service.list_trims(make="Honda", model="Pilot", year="2026")

        assert result.options == ["Black Edition", "Touring", "TrailSport AWD"]
        assert result.source == "epa_fueleconomy"
        assert result.allow_custom is False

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
