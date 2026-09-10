from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Literal
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from openai import AsyncOpenAI
from services.ai_runtime import responses_parse
from openai.types.responses.parsed_response import ParsedResponse
from pydantic import BaseModel, Field
from pypdf import PdfReader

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


def _looks_like_gibberish_title(value: str) -> bool:
    normalized = _normalize_string(value)
    if not normalized:
        return True

    compact = normalized.replace(" ", "")
    if not compact:
        return True
    if "\ufffd" in compact:
        return True

    safe_ascii = sum(1 for char in compact if char.isascii() and (char.isalnum() or char in ".,:&'\"/()-_|"))
    non_ascii = sum(1 for char in compact if not char.isascii())
    safe_ratio = safe_ascii / len(compact)

    if non_ascii and safe_ratio < 0.65:
        return True
    if " " not in normalized and len(compact) >= 18 and non_ascii >= 4:
        return True
    if len(compact) >= 24 and safe_ratio < 0.55:
        return True
    return False


def _normalize_source_title(value: str | None, url: str) -> str:
    normalized = _normalize_string(value or "")
    if not normalized or _looks_like_gibberish_title(normalized):
        return _source_title_from_url(url)
    return normalized[:96]


def _source_url_is_non_us(url: str) -> bool:
    parsed = urlparse(url)
    hostname = parsed.netloc.casefold().strip()
    path = parsed.path.casefold()
    query = parsed.query.casefold()
    combined = f"{hostname}{path}?{query}"

    if not hostname or parsed.scheme not in {"http", "https"}:
        return True
    if hostname.endswith(".ca") or ".gc.ca" in hostname:
        return True
    if any(marker in combined for marker in ("ford.ca", "nrcan.gc.ca", "energuide", "vehicules.nrcan.gc.ca")):
        return True
    return False


def _should_inspect_pdf_source(url: str) -> bool:
    lowered = url.casefold()
    return ".pdf" in lowered or "windowsticker" in lowered


def _extract_pdf_text_excerpt(url: str) -> str | None:
    request = Request(url, headers={"User-Agent": "OTDZEN/1.0"})

    try:
        with urlopen(request, timeout=5) as response:
            content_type = response.headers.get("Content-Type", "").casefold()
            if "pdf" not in content_type and not _should_inspect_pdf_source(url):
                return ""
            payload = response.read()
    except Exception:
        return None

    try:
        reader = PdfReader(BytesIO(payload))
        if not reader.pages:
            return ""
        return _normalize_string(reader.pages[0].extract_text() or "")
    except Exception:
        return None


def _pdf_text_is_canadian_window_sticker(text: str) -> bool:
    lowered = text.casefold()
    explicit_markers = (
        "ford.ca",
        "energuide",
        "nrcan.gc.ca",
        "vehicule",
        "vehicules",
        "gst/hst",
        "not intended for sale or registration in us",
    )
    marker_hits = sum(1 for marker in explicit_markers if marker in lowered)
    return marker_hits >= 2 or "not intended for sale or registration in us" in lowered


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
        client = AsyncOpenAI(api_key=api_key, max_retries=0)

        try:
            response = await responses_parse(client, "pricing_guidance",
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
                            "Use only current U.S. sources. Never use Canadian or other non-U.S. sources, "
                            "including non-U.S. window stickers. "
                            "Prefer official U.S. manufacturer pricing pages, current U.S. dealer inventory pages "
                            "within the requested radius, and reputable U.S. automotive pricing coverage when needed. "
                            "Most live market evidence should come from dealers in the purchase state and inside the requested radius. "
                            "If you cannot verify current local dealer inventory inside that radius, say so in rationale and fall back to official U.S. pricing pages instead of using distant dealer pages. "
                            "Return disciplined, buyer-friendly guidance that is still anchored to current evidence. "
                            "If the provided trim is partial or ambiguous, resolve it to the closest official trim "
                            "name or pricing basis you can support from current sources and return that in resolved_trim. "
                            "resolved_trim must be a short trim label only, with no explanation. "
                            "Set suggested_msrp_cap to the realistic maximum sticker cap for the selected trim in the "
                            "current U.S. market, including destination when clearly listed, but excluding dealer add-ons. "
                            "If local U.S. inventory shows option packages, paint, or drivetrain differences above a base trim price, "
                            "do not fall back to a lower base MSRP cap. "
                            "Set suggested_target_otd to a clean out-the-door target for the purchase state, "
                            "assuming a disciplined buyer shopping within the requested radius and excluding junk add-ons. "
                            "Treat dealer advertised prices as pre-tax and pre-fee unless the source explicitly says out-the-door. "
                            "Do not invent a flat percentage discount or generic market adjustment. "
                            "If you must make an assumption to price a partial trim, explain the assumption in rationale. "
                            "At least one rationale bullet must state whether the guidance is trim-level only or tied to an exact local VIN, "
                            "and must note when drivetrain, color, and option packages can materially change the sticker. "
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

        parsed = response.output_parsed if response is not None else None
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
        sources = await self._extract_sources(response)
        if not sources:
            return VehiclePricingGuidanceOut(source="manual_only")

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

    async def _extract_sources(self, response: ParsedResponse[PricingGuidanceResult]) -> list[VehiclePricingSourceOut]:
        candidates: list[tuple[str, str | None]] = []

        for output in response.output:
            if output.type != "message":
                continue
            for content in output.content:
                if content.type != "output_text":
                    continue
                for annotation in content.annotations:
                    if annotation.type != "url_citation":
                        continue
                    candidates.append((annotation.url, annotation.title))

        for output in response.output:
            if output.type != "web_search_call":
                continue
            action = getattr(output, "action", None)
            if action is None or action.type != "search" or not action.sources:
                continue
            for source in action.sources:
                candidates.append((source.url, getattr(source, "title", None)))

        deduped: dict[str, VehiclePricingSourceOut] = {}
        for url, title in candidates:
            if url in deduped or not await self._is_allowed_source(url):
                continue
            deduped[url] = VehiclePricingSourceOut(title=_normalize_source_title(title, url), url=url)
            if len(deduped) >= 5:
                break

        return list(deduped.values())[:5]

    async def _is_allowed_source(self, url: str) -> bool:
        if _source_url_is_non_us(url):
            return False
        if not _should_inspect_pdf_source(url):
            return True

        pdf_text = await asyncio.to_thread(_extract_pdf_text_excerpt, url)
        if pdf_text is None:
            return "windowsticker" not in url.casefold()
        if _pdf_text_is_canadian_window_sticker(pdf_text):
            return False
        return True


intake_pricing_guidance_service = IntakePricingGuidanceService()
