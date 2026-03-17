from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlparse

from openai import AsyncOpenAI
from openai.types.responses.parsed_response import ParsedResponse
from pydantic import BaseModel, Field

from packages.core.enums import FinanceMode
from packages.core.us_states import us_state_name
from packages.schemas.core import VehiclePricingGuidanceOut, VehiclePricingSourceOut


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


def _normalize_string(value: str) -> str:
    return " ".join(value.strip().split())


def _normalize_rationale(value: str) -> str:
    without_inline_citations = re.sub(r"\s*\(\[[^\]]+\]\([^)]+\)\)", "", value)
    return _normalize_string(without_inline_citations)


def _normalize_resolved_trim(value: str, *, year: str, make: str, model: str) -> str:
    cleaned = _normalize_string(value)
    cleaned = re.sub(r"\s*\(.*\)$", "", cleaned)
    cleaned = re.sub(r"\s+[—-]\s+.*$", "", cleaned)

    for prefix in (
        f"{year} {make} {model} ",
        f"{make} {model} ",
    ):
        if cleaned.casefold().startswith(prefix.casefold()):
            cleaned = cleaned[len(prefix):].strip()
            break

    return cleaned


def _normalize_money(value: float | None) -> float | None:
    if value is None:
        return None
    rounded = round(float(value))
    return rounded if rounded > 0 else None


def _source_title_from_url(url: str) -> str:
    hostname = urlparse(url).netloc.replace("www.", "").strip()
    return hostname or "Source"


@dataclass(slots=True)
class CacheEntry:
    value: VehiclePricingGuidanceOut
    expires_at: float


class PricingGuidanceResult(BaseModel):
    resolved_trim: str | None = None
    suggested_msrp_cap: float | None = None
    suggested_target_otd: float | None = None
    confidence: Literal["low", "medium", "high"] = "low"
    rationale: list[str] = Field(default_factory=list)


class IntakePricingGuidanceService:
    def __init__(self) -> None:
        self._cache: dict[str, CacheEntry] = {}
        self._cache_lock = asyncio.Lock()

    async def get_guidance(
        self,
        *,
        purchase_state: str,
        year: str,
        make: str,
        model: str,
        trim: str,
        radius_miles: int,
        finance_mode: FinanceMode,
    ) -> VehiclePricingGuidanceOut:
        normalized_state = purchase_state.strip().upper()
        normalized_year = year.strip()
        normalized_make = _normalize_string(make)
        normalized_model = _normalize_string(model)
        normalized_trim = _normalize_string(trim)

        if not all([normalized_state, normalized_year, normalized_make, normalized_model, normalized_trim]):
            return VehiclePricingGuidanceOut(source="manual_only")

        cache_key = (
            f"guidance:{normalized_state}:{normalized_year}:"
            f"{normalized_make.casefold()}:{normalized_model.casefold()}:{normalized_trim.casefold()}:"
            f"{radius_miles}:{finance_mode.value}"
        )
        return await self._cached_guidance(
            cache_key=cache_key,
            ttl_seconds=_cache_ttl_seconds("OTDZEN_PRICING_GUIDANCE_TTL_SECONDS", 60 * 60 * 6),
            loader=lambda: self._load_guidance(
                purchase_state=normalized_state,
                year=normalized_year,
                make=normalized_make,
                model=normalized_model,
                trim=normalized_trim,
                radius_miles=radius_miles,
                finance_mode=finance_mode,
            ),
        )

    async def _cached_guidance(
        self,
        *,
        cache_key: str,
        ttl_seconds: int,
        loader,
    ) -> VehiclePricingGuidanceOut:
        now = time.monotonic()
        async with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and cached.expires_at > now:
                return cached.value

        loaded = await loader()

        async with self._cache_lock:
            self._cache[cache_key] = CacheEntry(value=loaded, expires_at=time.monotonic() + ttl_seconds)
        return loaded

    async def _load_guidance(
        self,
        *,
        purchase_state: str,
        year: str,
        make: str,
        model: str,
        trim: str,
        radius_miles: int,
        finance_mode: FinanceMode,
    ) -> VehiclePricingGuidanceOut:
        if not _truthy_env("OTDZEN_ENABLE_AI_PRICING_GUIDANCE", True):
            return VehiclePricingGuidanceOut(source="manual_only")

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            return VehiclePricingGuidanceOut(source="manual_only")

        state_name = us_state_name(purchase_state) or purchase_state
        client = AsyncOpenAI(api_key=api_key)

        try:
            response = await client.responses.parse(
                model=os.getenv("OTDZEN_PRICING_GUIDANCE_MODEL", "gpt-5-mini"),
                include=["web_search_call.action.sources"],
                tools=[
                    {
                        "type": "web_search",
                        "search_context_size": "high",
                        "user_location": {
                            "type": "approximate",
                            "country": "US",
                            "region": state_name,
                        },
                    }
                ],
                text_format=PricingGuidanceResult,
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You generate current U.S. new-vehicle pricing guidance for a buyer intake form. "
                            "You must use web search before answering. "
                            "Prefer official manufacturer pricing pages, reputable automotive pricing coverage, "
                            "and current dealer inventory pages when needed. "
                            "Return conservative, buyer-friendly guidance, not dealer-optimistic numbers. "
                            "If the provided trim is partial or ambiguous, resolve it to the closest official trim "
                            "name or pricing basis you can support from current sources and return that in resolved_trim. "
                            "resolved_trim must be a short trim label only, with no explanation. "
                            "Set suggested_msrp_cap to the realistic maximum sticker cap for the exact trim, "
                            "including destination when clearly listed, but excluding dealer add-ons. "
                            "Set suggested_target_otd to a clean out-the-door target for the purchase state, "
                            "assuming a disciplined buyer shopping within the requested radius and excluding junk add-ons. "
                            "If you must make an assumption to price a partial trim, choose a conservative, common trim "
                            "under that variant family and explain the assumption in rationale. "
                            "Use null when a number cannot be supported from current sources. "
                            "Keep rationale short and concrete. "
                            "Do not include raw URLs or citation markup inside rationale bullets."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Vehicle: {year} {make} {model} {trim}\n"
                            f"Purchase state: {state_name}\n"
                            f"Shopping radius: {radius_miles} miles\n"
                            f"Finance mode: {finance_mode.value}\n"
                            "Return current MSRP cap guidance and a clean target OTD guidance."
                        ),
                    },
                ],
            )
        except Exception:
            return VehiclePricingGuidanceOut(source="manual_only")

        parsed = response.output_parsed
        if parsed is None:
            return VehiclePricingGuidanceOut(source="manual_only")

        resolved_trim = _normalize_resolved_trim(parsed.resolved_trim or "", year=year, make=make, model=model) or None
        suggested_msrp_cap = _normalize_money(parsed.suggested_msrp_cap)
        suggested_target_otd = _normalize_money(parsed.suggested_target_otd)
        rationale = [
            bullet
            for bullet in (_normalize_rationale(item) for item in parsed.rationale[:4])
            if bullet
        ]
        sources = self._extract_sources(response)

        return VehiclePricingGuidanceOut(
            resolved_trim=resolved_trim,
            suggested_msrp_cap=suggested_msrp_cap,
            suggested_target_otd=suggested_target_otd,
            confidence=parsed.confidence,
            source="openai_web_search" if resolved_trim or suggested_msrp_cap or suggested_target_otd else "manual_only",
            rationale=rationale,
            sources=sources,
            researched_at=datetime.now(UTC),
        )

    def _extract_sources(self, response: ParsedResponse[PricingGuidanceResult]) -> list[VehiclePricingSourceOut]:
        deduped: dict[str, VehiclePricingSourceOut] = {}

        for output in response.output:
            if output.type != "message":
                continue
            for content in output.content:
                if content.type != "output_text":
                    continue
                for annotation in content.annotations:
                    if annotation.type != "url_citation":
                        continue
                    deduped.setdefault(
                        annotation.url,
                        VehiclePricingSourceOut(title=annotation.title or _source_title_from_url(annotation.url), url=annotation.url),
                    )

        if deduped:
            return list(deduped.values())[:5]

        for output in response.output:
            if output.type != "web_search_call":
                continue
            action = getattr(output, "action", None)
            if action is None or action.type != "search" or not action.sources:
                continue
            for source in action.sources:
                deduped.setdefault(
                    source.url,
                    VehiclePricingSourceOut(title=_source_title_from_url(source.url), url=source.url),
                )

        return list(deduped.values())[:5]


intake_pricing_guidance_service = IntakePricingGuidanceService()
