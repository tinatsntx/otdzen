from __future__ import annotations

import os
import re
from urllib.parse import urlparse

from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.us_states import us_state_name
from packages.db.models import Dealer, VehicleRequest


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
    return " ".join((value or "").strip().split())


def _normalize_domain(value: str | None) -> str:
    cleaned = _normalize_text(value).lower()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned if "://" in cleaned else f"https://{cleaned}")
    hostname = parsed.netloc or parsed.path
    hostname = hostname.split("/")[0].strip().lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]
    return hostname


def _normalize_email(value: str | None) -> str:
    normalized = _normalize_text(value).lower()
    return normalized if "@" in normalized else ""


class DiscoveredDealerCandidate(BaseModel):
    rooftop_name: str
    city: str
    state: str
    primary_domain: str
    contact_email: str
    group_name: str | None = None
    contact_name: str | None = None


class DealerDiscoveryResult(BaseModel):
    dealers: list[DiscoveredDealerCandidate] = Field(default_factory=list)


class DealerDiscoveryService:
    async def discover_for_request(self, request: VehicleRequest, db: AsyncSession) -> list[Dealer]:
        if not _truthy_env("OTDZEN_ENABLE_AI_DEALER_DISCOVERY", True):
            return []

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        purchase_state = _normalize_text(request.purchase_state).upper()
        if not api_key or len(purchase_state) != 2:
            return []

        state_name = us_state_name(purchase_state) or purchase_state
        client = AsyncOpenAI(api_key=api_key)
        max_dealers = min(_int_env("OTDZEN_MAX_DISCOVERED_DEALERS", 20, 1), 40)

        try:
            response = await client.responses.parse(
                model=os.getenv("OTDZEN_DEALER_DISCOVERY_MODEL", "gpt-5-mini"),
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
                text_format=DealerDiscoveryResult,
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You discover official U.S. franchised new-car dealership rooftops for buyer outreach. "
                            "Return only official dealership domains, never aggregators, directories, or manufacturer locator pages. "
                            "Find dealerships for the requested make in the purchase state. "
                            "When a precise center point is not available, prioritize broad in-state coverage. "
                            "Only include rooftops where you can verify a usable dealership email address for internet sales, sales, new car sales, or contact. "
                            "primary_domain must be the dealership hostname only, with no path. "
                            "state must be a two-letter U.S. code. "
                            "Do not invent emails, domains, contact names, or group names. "
                            f"Return up to {max_dealers} rooftops."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Vehicle request: {request.year_range} {request.make} {request.model} {request.trim}\n"
                            f"Requested make: {request.make}\n"
                            f"Purchase state: {state_name}\n"
                            f"Search radius: {request.radius_miles} miles\n"
                            "Discover official dealership rooftops that should be contacted for a quote request."
                        ),
                    },
                ],
            )
        except Exception:
            return []

        parsed = response.output_parsed
        if parsed is None:
            return []

        discovered: list[Dealer] = []
        seen_keys: set[tuple[str, str]] = set()

        for candidate in parsed.dealers[:max_dealers]:
            normalized_domain = _normalize_domain(candidate.primary_domain)
            normalized_email = _normalize_email(candidate.contact_email)
            normalized_state = _normalize_text(candidate.state).upper()
            rooftop_name = _normalize_text(candidate.rooftop_name)
            city = _normalize_text(candidate.city)
            contact_name = _normalize_text(candidate.contact_name) or None
            group_name = _normalize_text(candidate.group_name) or rooftop_name

            if not normalized_domain or not normalized_email or len(normalized_state) != 2 or not rooftop_name or not city:
                continue

            dedupe_key = (normalized_domain, normalized_email)
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)

            existing_result = await db.execute(
                select(Dealer).where(
                    or_(
                        func.lower(Dealer.primary_domain) == normalized_domain,
                        func.lower(Dealer.contact_email) == normalized_email,
                    )
                )
            )
            dealer = existing_result.scalar_one_or_none()
            if dealer is None:
                dealer = Dealer(
                    rooftop_name=rooftop_name,
                    group_name=group_name,
                    state=normalized_state,
                    city=city,
                    franchise_brand=_normalize_text(request.make),
                    primary_domain=normalized_domain,
                    contact_name=contact_name,
                    contact_email=normalized_email,
                    response_score=0.35,
                    active=True,
                )
                db.add(dealer)
            else:
                dealer.rooftop_name = rooftop_name or dealer.rooftop_name
                dealer.group_name = group_name or dealer.group_name
                dealer.state = normalized_state or dealer.state
                dealer.city = city or dealer.city
                dealer.franchise_brand = _normalize_text(request.make) or dealer.franchise_brand
                dealer.primary_domain = normalized_domain or dealer.primary_domain
                dealer.contact_name = contact_name or dealer.contact_name
                dealer.contact_email = normalized_email or dealer.contact_email
                dealer.active = True
                dealer.response_score = max(float(dealer.response_score or 0.0), 0.35)

            await db.flush()
            discovered.append(dealer)

        return discovered


dealer_discovery_service = DealerDiscoveryService()
