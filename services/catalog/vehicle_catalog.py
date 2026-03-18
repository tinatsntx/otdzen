from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from packages.schemas.core import VehicleCatalogOptionsOut

NHTSA_BASE_URL = "https://vpic.nhtsa.dot.gov/api/vehicles"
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

@dataclass(slots=True)
class CacheEntry:
    value: VehicleCatalogOptionsOut
    expires_at: float


class TrimSuggestionResult(BaseModel):
    trims: list[str] = Field(default_factory=list)


class ModelSuggestionResult(BaseModel):
    models: list[str] = Field(default_factory=list)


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
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            continue
        key = cleaned.casefold()
        deduped.setdefault(key, cleaned)
    return [deduped[key] for key in sorted(deduped)]


def _normalize_make_name(value: object) -> str:
    cleaned = " ".join(str(value).strip().split())
    return cleaned.title() if cleaned else ""


def _year_options() -> list[str]:
    current_year = datetime.utcnow().year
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
        payload = await self._fetch_nhtsa_json(
            f"GetModelsForMakeYear/make/{quote(make)}/modelyear/{quote(year)}"
        )
        results = payload.get("Results", []) if isinstance(payload, dict) else []
        options = _normalize_options(
            [
                str(item.get("Model_Name", "")).strip()
                for item in results
                if isinstance(item, dict)
            ]
        )
        if options:
            return VehicleCatalogOptionsOut(
                options=options,
                source="nhtsa_vpic",
                allow_custom=False,
            )

        ai_options = await self._generate_model_suggestions(make=make, year=year)
        return VehicleCatalogOptionsOut(
            options=ai_options,
            source="openai_model_suggestions" if ai_options else "manual_only",
            allow_custom=True,
        )

    async def _load_trim_suggestions(self, *, make: str, model: str, year: str) -> VehicleCatalogOptionsOut:
        options = await self._generate_trim_suggestions(make=make, model=model, year=year)
        return VehicleCatalogOptionsOut(
            options=options,
            source="openai_trim_suggestions" if options else "manual_only",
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
                        model=os.getenv("OTDZEN_CATALOG_MODEL", "gpt-4o-mini"),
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
                return _normalize_options(result.trims[:12])
            except Exception:
                if attempt == 1:
                    return []
                await asyncio.sleep(0.5)

        return []

    async def _generate_model_suggestions(self, *, make: str, year: str) -> list[str]:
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
                        model=os.getenv("OTDZEN_CATALOG_MODEL", "gpt-4o-mini"),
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


vehicle_catalog_service = VehicleCatalogService()
