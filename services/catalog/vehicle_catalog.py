from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import quote
from xml.etree import ElementTree

import httpx
from pydantic import BaseModel, Field

from packages.core.time import utc_now
from packages.schemas.core import VehicleCatalogOptionsOut

NHTSA_BASE_URL = "https://vpic.nhtsa.dot.gov/api/vehicles"
FUEL_ECONOMY_MENU_URL = "https://www.fueleconomy.gov/ws/rest/vehicle/menu"
NHTSA_RELEVANT_VEHICLE_TYPES = ("car", "truck", "mpv")
DEFAULT_MAKES = [
    "Acura",
    "Audi",
    "BMW",
    "Buick",
    "Cadillac",
    "Chevrolet",
    "Chrysler",
    "Dodge",
    "Ford",
    "Genesis",
    "GMC",
    "Honda",
    "Hyundai",
    "Jeep",
    "Kia",
    "Lexus",
    "Mazda",
    "Mercedes-Benz",
    "Nissan",
    "Ram",
    "Subaru",
    "Tesla",
    "Toyota",
    "Volkswagen",
    "Volvo",
]

OFFICIAL_TRIM_OVERRIDES: dict[tuple[str, str, str], list[str]] = {
    (
        "2026",
        "toyota",
        "rav4",
    ): [
        "LE",
        "SE",
        "XLE Premium",
        "Woodland",
        "XSE",
        "Limited",
        "GR SPORT",
    ],
    (
        "2026",
        "toyota",
        "rav4 plug-in hybrid",
    ): [
        "SE",
        "Woodland",
        "XSE",
        "GR SPORT",
    ],
    (
        "2026",
        "toyota",
        "rav4 prime (phev)",
    ): [
        "SE",
        "Woodland",
        "XSE",
        "GR SPORT",
    ],
    (
        "2026",
        "lexus",
        "lx",
    ): [
        "LX 600 Premium",
        "LX 600 F SPORT Handling",
        "LX 600 Luxury",
        "LX 700h Overtrail",
        "LX 700h F SPORT Handling",
        "LX 700h Luxury",
        "LX 700h Ultra Luxury",
    ],
}

OFFICIAL_EXTERIOR_COLOR_OVERRIDES: dict[tuple[str, str, str], list[str]] = {
    (
        "2026",
        "toyota",
        "rav4",
    ): [
        "Everest",
        "Meteor Shower",
        "Urban Rock",
        "Storm Cloud",
        "Midnight Black Metallic",
        "Wind Chill Pearl",
        "Ruby Flare Pearl",
        "Blueprint",
        "Ice Cap",
        "Meteor Shower/Black",
        "Storm Cloud/Black",
        "Wind Chill Pearl/Black",
        "Supersonic Red/Black",
    ],
    (
        "2026",
        "toyota",
        "rav4 plug-in hybrid",
    ): [
        "Everest",
        "Meteor Shower",
        "Urban Rock",
        "Storm Cloud",
        "Midnight Black Metallic",
        "Wind Chill Pearl",
        "Ruby Flare Pearl",
        "Blueprint",
        "Ice Cap",
        "Meteor Shower/Black",
        "Storm Cloud/Black",
        "Wind Chill Pearl/Black",
        "Supersonic Red/Black",
    ],
    (
        "2026",
        "toyota",
        "rav4 prime (phev)",
    ): [
        "Everest",
        "Meteor Shower",
        "Urban Rock",
        "Storm Cloud",
        "Midnight Black Metallic",
        "Wind Chill Pearl",
        "Ruby Flare Pearl",
        "Blueprint",
        "Ice Cap",
        "Meteor Shower/Black",
        "Storm Cloud/Black",
        "Wind Chill Pearl/Black",
        "Supersonic Red/Black",
    ],
}


@dataclass(slots=True)
class CacheEntry:
    value: VehicleCatalogOptionsOut
    expires_at: float


class TrimSuggestionResult(BaseModel):
    trims: list[str] = Field(default_factory=list)


class ModelSuggestionResult(BaseModel):
    models: list[str] = Field(default_factory=list)


class ExteriorColorSuggestionResult(BaseModel):
    colors: list[str] = Field(default_factory=list)


def _collapse_whitespace(value: str) -> str:
    return " ".join(value.strip().split())


def _truthy_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _cache_ttl_seconds(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(int(raw), 30)
    except ValueError:
        return default


def _normalize_options(values: list[str]) -> list[str]:
    deduped: dict[str, str] = {}
    for value in values:
        cleaned = _collapse_whitespace(value)
        if not cleaned:
            continue
        key = cleaned.casefold()
        deduped.setdefault(key, cleaned)
    return [deduped[key] for key in sorted(deduped)]


def _normalize_ordered_options(values: list[str]) -> list[str]:
    deduped: dict[str, str] = {}
    for value in values:
        cleaned = _collapse_whitespace(value)
        if not cleaned:
            continue
        deduped.setdefault(cleaned.casefold(), cleaned)
    return list(deduped.values())


def _normalize_make_name(value: object) -> str:
    cleaned = _collapse_whitespace(str(value))
    return cleaned.title() if cleaned else ""


def _canonical_model_catalog_value(value: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", " ", value)
    cleaned = cleaned.replace("/", " ")
    return _collapse_whitespace(cleaned).casefold()


def _official_trim_override_key(*, make: str, model: str, year: str) -> tuple[str, str, str]:
    return (year.strip(), _collapse_whitespace(make).casefold(), _collapse_whitespace(model).casefold())


def _official_color_override_key(*, make: str, model: str, year: str) -> tuple[str, str, str]:
    return (year.strip(), _collapse_whitespace(make).casefold(), _collapse_whitespace(model).casefold())


def _looks_like_non_trim_catalog_option(value: str) -> bool:
    normalized = _collapse_whitespace(value).casefold()
    if not normalized:
        return False

    if normalized in {
        "awd",
        "fwd",
        "rwd",
        "4wd",
        "2wd",
        "4x4",
        "front-wheel drive",
        "front wheel drive",
        "rear-wheel drive",
        "rear wheel drive",
        "all-wheel drive",
        "all wheel drive",
        "four-wheel drive",
        "four wheel drive",
    }:
        return True

    if "energy capacity" in normalized or re.search(r"\b\d{3}/\d{2}r\d{2}\b", normalized):
        return True

    starts_with_transmission = re.match(
        r"^(auto|automatic|manual|man|cvt|single-speed|single speed|direct drive)(\b|\s|\()",
        normalized,
    )
    has_cylinder_count = re.search(r"\b\d+\s*cyl\b", normalized)
    has_displacement = re.search(r"\b\d+(?:\.\d+)?\s*l\b", normalized)
    has_gear_count = re.search(r"\b\d+\s*(?:spd|speed)\b", normalized)
    has_variable_gear_label = "variable gear ratios" in normalized
    return bool(
        starts_with_transmission
        and (
            has_cylinder_count
            or has_displacement
            or has_gear_count
            or has_variable_gear_label
        )
    )


def _normalize_trim_options(values: list[str]) -> list[str]:
    return _normalize_options(
        [
            value
            for value in values
            if not _looks_like_non_trim_catalog_option(value)
        ]
    )


def _matches_official_model_catalog(candidate: str, official_variants: list[str]) -> bool:
    normalized_candidate = _canonical_model_catalog_value(candidate)
    if not normalized_candidate:
        return False

    for variant in official_variants:
        normalized_variant = _canonical_model_catalog_value(variant)
        if (
            normalized_variant == normalized_candidate
            or normalized_variant.startswith(f"{normalized_candidate} ")
            or normalized_candidate.startswith(f"{normalized_variant} ")
        ):
            return True

    return False


def _year_options() -> list[str]:
    current_year = utc_now().year
    min_year = int(os.getenv("OTDZEN_CATALOG_MIN_YEAR", str(current_year - 1)))
    max_year = int(os.getenv("OTDZEN_CATALOG_MAX_YEAR", str(current_year + 2)))
    if min_year > max_year:
        min_year, max_year = max_year, min_year
    return [str(year) for year in range(max_year, min_year - 1, -1)]


class VehicleCatalogService:
    def __init__(self) -> None:
        self._cache: dict[str, CacheEntry] = {}
        self._cache_lock = asyncio.Lock()

    async def list_years(self) -> VehicleCatalogOptionsOut:
        return VehicleCatalogOptionsOut(
            options=_year_options(),
            source="otdzen_static_years",
            allow_custom=False,
        )

    async def list_makes(self) -> VehicleCatalogOptionsOut:
        return await self._cached_options(
            cache_key="makes",
            ttl_seconds=_cache_ttl_seconds("OTDZEN_CATALOG_MAKES_TTL_SECONDS", 60 * 60 * 24),
            loader=self._load_makes,
        )

    async def list_models(self, *, make: str, year: str) -> VehicleCatalogOptionsOut:
        normalized_make = " ".join(make.strip().split())
        normalized_year = year.strip()
        if not normalized_make or not normalized_year:
            return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)

        return await self._cached_options(
            cache_key=f"models:{normalized_year}:{normalized_make.casefold()}",
            ttl_seconds=_cache_ttl_seconds("OTDZEN_CATALOG_MODELS_TTL_SECONDS", 60 * 60 * 24),
            cache_empty=False,
            loader=lambda: self._load_models(make=normalized_make, year=normalized_year),
        )

    async def list_trims(self, *, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
        normalized_make = " ".join(make.strip().split())
        normalized_model = " ".join(model.strip().split())
        normalized_year = year.strip()
        if not normalized_make or not normalized_model or not normalized_year:
            return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)

        if not await self.is_supported_model(make=normalized_make, model=normalized_model, year=normalized_year):
            return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)

        return await self._cached_options(
            cache_key=f"trims:{normalized_year}:{normalized_make.casefold()}:{normalized_model.casefold()}",
            ttl_seconds=_cache_ttl_seconds("OTDZEN_CATALOG_TRIMS_TTL_SECONDS", 60 * 60 * 24 * 7),
            cache_empty=False,
            loader=lambda: self._load_trim_suggestions(
                make=normalized_make,
                model=normalized_model,
                year=normalized_year,
            ),
        )

    async def list_exterior_colors(self, *, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
        normalized_make = " ".join(make.strip().split())
        normalized_model = " ".join(model.strip().split())
        normalized_year = year.strip()
        if not normalized_make or not normalized_model or not normalized_year:
            return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)

        if not await self.is_supported_model(make=normalized_make, model=normalized_model, year=normalized_year):
            return VehicleCatalogOptionsOut(options=[], source="manual_only", allow_custom=True)

        return await self._cached_options(
            cache_key=f"colors:{normalized_year}:{normalized_make.casefold()}:{normalized_model.casefold()}",
            ttl_seconds=_cache_ttl_seconds("OTDZEN_CATALOG_COLORS_TTL_SECONDS", 60 * 60 * 24 * 7),
            cache_empty=False,
            loader=lambda: self._load_exterior_color_suggestions(
                make=normalized_make,
                model=normalized_model,
                year=normalized_year,
            ),
        )

    async def _cached_options(
        self,
        *,
        cache_key: str,
        ttl_seconds: int,
        cache_empty: bool = True,
        loader: Callable[[], Awaitable[VehicleCatalogOptionsOut]],
    ) -> VehicleCatalogOptionsOut:
        now = time.monotonic()
        async with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and cached.expires_at > now:
                return cached.value

        loaded = await loader()
        if not cache_empty and not loaded.options:
            return loaded

        async with self._cache_lock:
            self._cache[cache_key] = CacheEntry(value=loaded, expires_at=time.monotonic() + ttl_seconds)
        return loaded

    async def is_supported_model(self, *, make: str, model: str, year: str) -> bool:
        normalized_make = _collapse_whitespace(make)
        normalized_model = _collapse_whitespace(model)
        normalized_year = year.strip()
        if not normalized_make or not normalized_model or not normalized_year:
            return False

        official_variants = await self._load_official_model_variants(make=normalized_make, year=normalized_year)
        if official_variants:
            return _matches_official_model_catalog(normalized_model, official_variants)

        catalog_models = await self.list_models(make=normalized_make, year=normalized_year)
        if catalog_models.options:
            return normalized_model.casefold() in {option.casefold() for option in catalog_models.options}

        # If no authoritative or fallback catalog exists, avoid blocking truly new/rare vehicles.
        return True

    async def _load_makes(self) -> VehicleCatalogOptionsOut:
        payloads = await asyncio.gather(
            *(
                self._fetch_nhtsa_json(f"GetMakesForVehicleType/{quote(vehicle_type)}")
                for vehicle_type in NHTSA_RELEVANT_VEHICLE_TYPES
            )
        )
        available_keys = {
            normalized_make.casefold()
            for payload in payloads
            for item in (payload.get("Results", []) if isinstance(payload, dict) else [])
            if isinstance(item, dict)
            for normalized_make in [
                _normalize_make_name(item.get("Make_Name") or item.get("MakeName") or "")
            ]
            if normalized_make
        }
        filtered_options = [
            make
            for make in DEFAULT_MAKES
            if make.casefold() in available_keys
        ]
        if filtered_options:
            return VehicleCatalogOptionsOut(
                options=filtered_options,
                source="otdzen_us_major_makes",
                allow_custom=True,
            )
        return VehicleCatalogOptionsOut(options=DEFAULT_MAKES, source="otdzen_fallback", allow_custom=True)

    async def _load_models(self, *, make: str, year: str) -> VehicleCatalogOptionsOut:
        official_variants, nhtsa_options = await asyncio.gather(
            self._load_official_model_variants(make=make, year=year),
            self._load_models_from_nhtsa(make=make, year=year),
        )
        if official_variants:
            filtered_nhtsa = [
                option
                for option in nhtsa_options
                if _matches_official_model_catalog(option, official_variants)
            ]
            if filtered_nhtsa:
                return VehicleCatalogOptionsOut(
                    options=filtered_nhtsa,
                    source="epa_fueleconomy+nhtsa_vpic",
                    allow_custom=False,
                )

            ai_options = await self._generate_model_suggestions(make=make, year=year)
            filtered_ai = [
                option
                for option in ai_options
                if _matches_official_model_catalog(option, official_variants)
            ]
            return VehicleCatalogOptionsOut(
                options=filtered_ai,
                source="epa_fueleconomy+openai_model_suggestions" if filtered_ai else "manual_only",
                allow_custom=not bool(filtered_ai),
            )

        if nhtsa_options:
            return VehicleCatalogOptionsOut(
                options=nhtsa_options,
                source="nhtsa_vpic",
                allow_custom=False,
            )

        ai_options = await self._generate_model_suggestions(make=make, year=year)
        return VehicleCatalogOptionsOut(
            options=ai_options,
            source="openai_model_suggestions" if ai_options else "manual_only",
            allow_custom=not bool(ai_options),
        )

    async def _load_models_from_nhtsa(self, *, make: str, year: str) -> list[str]:
        payload = await self._fetch_nhtsa_json(
            f"GetModelsForMakeYear/make/{quote(make)}/modelyear/{quote(year)}"
        )
        results = payload.get("Results", []) if isinstance(payload, dict) else []
        return _normalize_options(
            [
                str(item.get("Model_Name", "")).strip()
                for item in results
                if isinstance(item, dict)
                and _normalize_make_name(item.get("Make_Name") or item.get("MakeName") or "") == _normalize_make_name(make)
                and str(item.get("Model_Name", "")).strip()
            ]
        )

    async def _load_official_model_variants(self, *, make: str, year: str) -> list[str]:
        payload = await self._fetch_fuel_economy_menu("model", make=make, year=year)
        return _normalize_options(payload)

    async def _load_official_trim_variants(self, *, make: str, model: str, year: str) -> list[str]:
        override = OFFICIAL_TRIM_OVERRIDES.get(_official_trim_override_key(make=make, model=model, year=year))
        if override:
            return _normalize_ordered_options(override)
        payload = await self._fetch_fuel_economy_menu("options", make=make, model=model, year=year)
        return _normalize_trim_options(payload)

    async def _load_trim_suggestions(self, *, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
        official_options = await self._load_official_trim_variants(make=make, model=model, year=year)
        if official_options:
            override = OFFICIAL_TRIM_OVERRIDES.get(_official_trim_override_key(make=make, model=model, year=year))
            return VehicleCatalogOptionsOut(
                options=official_options,
                source="official_trim_override" if override else "epa_fueleconomy",
                allow_custom=False,
            )

        options = await self._generate_trim_suggestions(make=make, model=model, year=year)
        return VehicleCatalogOptionsOut(
            options=options,
            source="openai_trim_suggestions" if options else "manual_only",
            allow_custom=True,
        )

    async def _load_exterior_color_suggestions(self, *, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
        override = OFFICIAL_EXTERIOR_COLOR_OVERRIDES.get(_official_color_override_key(make=make, model=model, year=year))
        if override:
            return VehicleCatalogOptionsOut(
                options=_normalize_ordered_options(override),
                source="official_color_override",
                allow_custom=True,
            )

        options = await self._generate_exterior_color_suggestions(make=make, model=model, year=year)
        return VehicleCatalogOptionsOut(
            options=options,
            source="openai_color_suggestions" if options else "manual_only",
            allow_custom=True,
        )

    async def _fetch_nhtsa_json(self, path: str) -> dict[str, object]:
        timeout_seconds = float(os.getenv("OTDZEN_CATALOG_HTTP_TIMEOUT_SECONDS", "10"))
        url = f"{NHTSA_BASE_URL}/{path}"
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                response = await client.get(url, params={"format": "json"})
                response.raise_for_status()
                payload = response.json()
                return payload if isinstance(payload, dict) else {}
        except (httpx.HTTPError, ValueError):
            return {}

    async def _fetch_fuel_economy_menu(self, menu_name: str, **params: str) -> list[str]:
        timeout_seconds = float(os.getenv("OTDZEN_CATALOG_HTTP_TIMEOUT_SECONDS", "10"))
        url = f"{FUEL_ECONOMY_MENU_URL}/{menu_name}"
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
            root = ElementTree.fromstring(response.text)
        except (httpx.HTTPError, ElementTree.ParseError, ValueError):
            return []

        return [
            _collapse_whitespace(text_node.text or "")
            for text_node in root.findall("./menuItem/text")
            if _collapse_whitespace(text_node.text or "")
        ]

    async def _generate_trim_suggestions(self, *, make: str, model: str, year: str) -> list[str]:
        if not _truthy_env("OTDZEN_ENABLE_AI_CATALOG_TRIMS", True):
            return []

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            return []

        try:
            import instructor
            from openai import AsyncOpenAI
        except ImportError:
            return []

        client = instructor.from_openai(AsyncOpenAI(api_key=api_key))
        for attempt in range(2):
            try:
                result = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=os.getenv("OTDZEN_CATALOG_MODEL", "gpt-5-mini"),
                        temperature=0,
                        response_model=TrimSuggestionResult,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You maintain a US-market new-vehicle shopping catalog. "
                                    "Return only official trim names for the exact year, make, and model. "
                                    "If you are not confident, return an empty list. "
                                    "Do not include colors, drivetrain labels, packages, or dealer add-ons unless they are part of the trim name."
                                ),
                            },
                            {
                                "role": "user",
                                "content": f"Year: {year}\nMake: {make}\nModel: {model}\nReturn up to 12 trim names.",
                            },
                        ],
                    ),
                    timeout=float(os.getenv("OTDZEN_CATALOG_LLM_TIMEOUT_SECONDS", "20")),
                )
                return _normalize_trim_options(result.trims[:12])
            except Exception:
                if attempt == 1:
                    return []
                await asyncio.sleep(0.5)

        return []

    async def _generate_model_suggestions(self, *, make: str, year: str) -> list[str]:
        if not _truthy_env("OTDZEN_ENABLE_AI_CATALOG_MODELS", True):
            return []

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            return []

        try:
            import instructor
            from openai import AsyncOpenAI
        except ImportError:
            return []

        client = instructor.from_openai(AsyncOpenAI(api_key=api_key))
        for attempt in range(2):
            try:
                result = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=os.getenv("OTDZEN_CATALOG_MODEL", "gpt-5-mini"),
                        temperature=0,
                        response_model=ModelSuggestionResult,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You maintain a US-market new-vehicle shopping catalog. "
                                    "Return only official model names for the exact year and make. "
                                    "Do not include trims, body styles, option packages, dealer labels, or duplicate aliases. "
                                    "If you are not confident, return an empty list."
                                ),
                            },
                            {
                                "role": "user",
                                "content": f"Year: {year}\nMake: {make}\nReturn up to 20 model names.",
                            },
                        ],
                    ),
                    timeout=float(os.getenv("OTDZEN_CATALOG_LLM_TIMEOUT_SECONDS", "20")),
                )
                return _normalize_options(result.models[:20])
            except Exception:
                if attempt == 1:
                    return []
                await asyncio.sleep(0.5)

        return []

    async def _generate_exterior_color_suggestions(self, *, make: str, model: str, year: str) -> list[str]:
        if not _truthy_env("OTDZEN_ENABLE_AI_CATALOG_COLORS", True):
            return []

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            return []

        try:
            import instructor
            from openai import AsyncOpenAI
        except ImportError:
            return []

        client = instructor.from_openai(AsyncOpenAI(api_key=api_key))
        for attempt in range(2):
            try:
                result = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=os.getenv("OTDZEN_CATALOG_MODEL", "gpt-5-mini"),
                        temperature=0,
                        response_model=ExteriorColorSuggestionResult,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You maintain a US-market new-vehicle shopping catalog. "
                                    "Return only official exterior paint color names for the exact year, make, and model. "
                                    "Include two-tone paint names when they are official factory choices. "
                                    "Do not include interior colors, packages, upholstery, wheels, or dealer add-ons. "
                                    "If you are not confident, return an empty list."
                                ),
                            },
                            {
                                "role": "user",
                                "content": f"Year: {year}\nMake: {make}\nModel: {model}\nReturn up to 16 exterior paint color names.",
                            },
                        ],
                    ),
                    timeout=float(os.getenv("OTDZEN_CATALOG_LLM_TIMEOUT_SECONDS", "20")),
                )
                return _normalize_ordered_options(result.colors[:16])
            except Exception:
                if attempt == 1:
                    return []
                await asyncio.sleep(0.5)

        return []


vehicle_catalog_service = VehicleCatalogService()
