from __future__ import annotations

import os
import re
from collections import defaultdict
from datetime import timedelta, datetime
from typing import Iterable, Literal

from openai import AsyncOpenAI
from services.ai_runtime import responses_parse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.core.us_states import us_state_name
from packages.db.models import Dealer, InventoryUnit, VehicleRequest


def _truthy_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int, minimum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(int(raw), minimum)
    except ValueError:
        return default


def _normalize_text(value: str | None) -> str:
    if value is None:
        return ""
    return " ".join(value.strip().split())


def _normalize_vehicle_token(value: str | None) -> str:
    cleaned = _normalize_text(value).casefold()
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split())


def _normalize_vin(value: str | None) -> str | None:
    normalized = re.sub(r"[^A-Za-z0-9]", "", value or "").upper()
    return normalized or None


def _normalize_money(value: float | None) -> float | None:
    if value is None:
        return None
    rounded = round(float(value))
    return rounded if rounded > 0 else None


def _trim_matches(request_trim: str | None, candidate_trim: str | None) -> bool:
    normalized_request = _normalize_vehicle_token(request_trim)
    normalized_candidate = _normalize_vehicle_token(candidate_trim)
    if not normalized_request or not normalized_candidate:
        return True
    if normalized_request == normalized_candidate:
        return True
    return (
        normalized_request in normalized_candidate
        or normalized_candidate in normalized_request
    )


def _drivetrain_matches(
    request_drivetrain: str | None, candidate_drivetrain: str | None
) -> bool:
    normalized_request = _normalize_vehicle_token(request_drivetrain)
    normalized_candidate = _normalize_vehicle_token(candidate_drivetrain)
    if not normalized_request or not normalized_candidate:
        return True
    return normalized_request == normalized_candidate


def _inventory_is_fresh(unit: InventoryUnit) -> bool:
    freshness_hours = _int_env("OTDZEN_INVENTORY_FRESHNESS_HOURS", 18, 1)
    if unit.last_seen_at is None:
        return False
    return unit.last_seen_at >= utc_now() - timedelta(hours=freshness_hours)


def inventory_unit_matches_request(
    unit: InventoryUnit, request: VehicleRequest
) -> bool:
    if _normalize_vehicle_token(unit.year_range) and _normalize_vehicle_token(
        unit.year_range
    ) != _normalize_vehicle_token(request.year_range):
        return False
    if _normalize_vehicle_token(unit.make) and _normalize_vehicle_token(
        unit.make
    ) != _normalize_vehicle_token(request.make):
        return False
    if _normalize_vehicle_token(unit.model) and _normalize_vehicle_token(
        unit.model
    ) != _normalize_vehicle_token(request.model):
        return False
    if not _trim_matches(request.trim, unit.trim):
        return False
    if not _drivetrain_matches(request.drivetrain, unit.drivetrain):
        return False
    availability = _normalize_vehicle_token(unit.availability_status)
    if availability in {"sold", "unavailable", "pending sold"}:
        return False
    return True


def inventory_sort_key(unit: InventoryUnit) -> tuple[float, float, str]:
    asking_price = (
        unit.advertised_price if unit.advertised_price is not None else float("inf")
    )
    msrp = unit.msrp if unit.msrp is not None else float("inf")
    return (
        asking_price,
        msrp,
        _normalize_vehicle_token(unit.vin or unit.stock_number or unit.listing_url),
    )


class DealerInventoryListing(BaseModel):
    listing_url: str
    vin: str | None = None
    stock_number: str | None = None
    year_range: str | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    drivetrain: str | None = None
    msrp: float | None = None
    advertised_price: float | None = None
    availability_status: Literal["in_stock", "incoming", "limited", "unknown"] = (
        "in_stock"
    )


class DealerInventorySearchResult(BaseModel):
    matches: list[DealerInventoryListing] = Field(default_factory=list)


class DealerInventoryResearchService:
    def __init__(self) -> None:
        self._recent_attempts: dict[str, datetime] = {}

    async def sync_inventory_for_request(
        self,
        request: VehicleRequest,
        dealers: Iterable[Dealer],
        db: AsyncSession,
    ) -> dict[int, list[InventoryUnit]]:
        dealer_list = list(dealers)
        if not dealer_list:
            return {}

        matches = await self.load_cached_matches(
            request, dealer_list, db, fresh_only=True
        )
        if not _truthy_env("OTDZEN_ENABLE_AI_DEALER_INVENTORY", True):
            return matches

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            return matches

        max_dealers = _int_env("OTDZEN_MAX_INVENTORY_RESEARCH_DEALERS", 4, 1)
        dealers_to_research = [
            dealer
            for dealer in dealer_list
            if dealer.id not in matches
            and dealer.primary_domain.strip()
            and self._should_attempt_research(request, dealer)
        ][:max_dealers]

        if not dealers_to_research:
            return matches

        client = AsyncOpenAI(api_key=api_key, max_retries=0)
        for dealer in dealers_to_research:
            listings = await self._research_dealer_inventory(
                client=client, dealer=dealer, request=request
            )
            self._mark_attempt(request, dealer)
            if not listings:
                continue
            await self._upsert_inventory_units(
                db, dealer=dealer, request=request, listings=listings
            )

        await db.flush()
        return await self.load_cached_matches(
            request, dealer_list, db, fresh_only=False
        )

    async def load_cached_matches(
        self,
        request: VehicleRequest,
        dealers: Iterable[Dealer],
        db: AsyncSession,
        *,
        fresh_only: bool,
    ) -> dict[int, list[InventoryUnit]]:
        dealer_ids = [dealer.id for dealer in dealers]
        if not dealer_ids:
            return {}

        result = await db.execute(
            select(InventoryUnit)
            .where(InventoryUnit.dealer_id.in_(dealer_ids))
            .order_by(InventoryUnit.last_seen_at.desc(), InventoryUnit.id.desc())
        )
        matches: dict[int, list[InventoryUnit]] = defaultdict(list)
        for unit in result.scalars().all():
            if fresh_only and not _inventory_is_fresh(unit):
                continue
            if inventory_unit_matches_request(unit, request):
                matches[unit.dealer_id].append(unit)

        for unit_list in matches.values():
            unit_list.sort(key=inventory_sort_key)
        return dict(matches)

    async def _research_dealer_inventory(
        self,
        *,
        client: AsyncOpenAI,
        dealer: Dealer,
        request: VehicleRequest,
    ) -> list[DealerInventoryListing]:
        state_name = us_state_name(dealer.state) or dealer.state

        try:
            response = await responses_parse(client, "dealer_inventory",
                tools=[
                    {
                        "type": "web_search",
                        "search_context_size": "medium",
                        "user_location": {
                            "type": "approximate",
                            "country": "US",
                            "region": state_name,
                        },
                    }
                ],
                text_format=DealerInventorySearchResult,
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You find exact current new-vehicle inventory on official dealer websites. "
                            "Search only the supplied dealer domain. "
                            "Return only exact or very close matches for the requested new vehicle. "
                            "listing_url must be an official dealer inventory or vehicle detail page. "
                            "Do not invent VINs, stock numbers, prices, or trims. "
                            "If the dealer site does not support an exact in-stock match, return an empty matches list."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Dealer: {dealer.rooftop_name}\n"
                            f"Dealer domain: {dealer.primary_domain}\n"
                            f"Dealer location: {dealer.city}, {dealer.state}\n"
                            f"Vehicle: {request.year_range} {request.make} {request.model} {request.trim}\n"
                            f"Requested drivetrain: {request.drivetrain or 'Any'}\n"
                            "Search only official pages on this dealer domain and return up to three likely in-stock matches."
                        ),
                    },
                ],
            )
        except Exception:
            return []

        parsed = response.output_parsed if response is not None else None
        if parsed is None:
            return []
        return parsed.matches[:3]

    def _research_cache_key(self, request: VehicleRequest, dealer: Dealer) -> str:
        return "|".join(
            [
                str(dealer.id),
                _normalize_vehicle_token(request.year_range),
                _normalize_vehicle_token(request.make),
                _normalize_vehicle_token(request.model),
                _normalize_vehicle_token(request.trim),
                _normalize_vehicle_token(request.drivetrain),
            ]
        )

    def _should_attempt_research(self, request: VehicleRequest, dealer: Dealer) -> bool:
        cache_key = self._research_cache_key(request, dealer)
        attempted_at = self._recent_attempts.get(cache_key)
        if attempted_at is None:
            return True
        cooldown_minutes = _int_env("OTDZEN_INVENTORY_RESEARCH_COOLDOWN_MINUTES", 30, 5)
        return attempted_at <= utc_now() - timedelta(minutes=cooldown_minutes)

    def _mark_attempt(self, request: VehicleRequest, dealer: Dealer) -> None:
        self._recent_attempts[self._research_cache_key(request, dealer)] = utc_now()

    async def _upsert_inventory_units(
        self,
        db: AsyncSession,
        *,
        dealer: Dealer,
        request: VehicleRequest,
        listings: list[DealerInventoryListing],
    ) -> None:
        normalized_vins = []
        urls = []
        for listing in listings:
            vin = _normalize_vin(listing.vin)
            if vin is not None:
                normalized_vins.append(vin)
            if listing.listing_url:
                urls.append(listing.listing_url)

        existing_by_vin: dict[str, InventoryUnit] = {}
        if normalized_vins:
            result = await db.execute(
                select(InventoryUnit).where(InventoryUnit.vin.in_(normalized_vins))
            )
            for unit in result.scalars().all():
                if unit.vin:
                    existing_by_vin[unit.vin] = unit

        existing_by_url: dict[str, InventoryUnit] = {}
        if urls:
            result = await db.execute(
                select(InventoryUnit).where(
                    InventoryUnit.dealer_id == dealer.id,
                    InventoryUnit.listing_url.in_(urls),
                )
            )
            for unit in result.scalars().all():
                if unit.listing_url:
                    existing_by_url[unit.listing_url] = unit

        for listing in listings:
            normalized_vin = _normalize_vin(listing.vin)
            existing = existing_by_vin.get(normalized_vin) if normalized_vin else None

            if existing is None:
                existing = existing_by_url.get(listing.listing_url)

            if existing is None:
                existing = InventoryUnit(dealer_id=dealer.id, first_seen_at=utc_now())
                db.add(existing)
                if normalized_vin:
                    existing_by_vin[normalized_vin] = existing
                if listing.listing_url:
                    existing_by_url[listing.listing_url] = existing

            existing.year_range = (
                _normalize_text(listing.year_range) or request.year_range
            )
            existing.make = _normalize_text(listing.make) or request.make
            existing.model = _normalize_text(listing.model) or request.model
            existing.trim = _normalize_text(listing.trim) or request.trim
            existing.drivetrain = (
                _normalize_text(listing.drivetrain) or request.drivetrain
            )
            existing.vin = normalized_vin
            existing.stock_number = _normalize_text(listing.stock_number) or None
            existing.msrp = _normalize_money(listing.msrp)
            existing.advertised_price = _normalize_money(listing.advertised_price)
            existing.listing_url = listing.listing_url
            existing.availability_status = listing.availability_status
            existing.source = "openai_web_search"
            existing.source_metadata = {
                "dealer_domain": dealer.primary_domain,
                "dealer_name": dealer.rooftop_name,
            }
            existing.last_seen_at = utc_now()


dealer_inventory_research_service = DealerInventoryResearchService()
