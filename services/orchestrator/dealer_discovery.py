from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.us_states import us_state_name
from packages.db.models import Dealer, VehicleRequest

logger = logging.getLogger("otdzen.dealer_discovery")

SEARCH_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 OTDZEN/1.0"
)
COMMON_CONTACT_PATHS = (
    "/contact-us",
    "/contact",
    "/internet-sales",
    "/sales",
    "/staff",
)
DIRECTORY_HOST_PATTERNS = (
    "autotrader.com",
    "cars.com",
    "carfax.com",
    "cargurus.com",
    "dealerinspire.com",
    "dealerrater.com",
    "duckduckgo.com",
    "edmunds.com",
    "facebook.com",
    "instagram.com",
    "mapquest.com",
    "yellowpages.com",
    "yelp.com",
)
UNWANTED_EMAIL_PREFIXES = (
    "privacy@",
    "support@",
    "customerservice@",
    "help@",
    "noreply@",
    "no-reply@",
)
UNWANTED_EMAIL_HOST_PATTERNS = ("sentry.io", "mailinator.com")
UNWANTED_EMAIL_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
)
GUESSED_EMAIL_ALIASES = ("sales", "contact", "info")
PREFERRED_EMAIL_TOKENS = (
    "internet",
    "sales",
    "quote",
    "contact",
    "info",
    "eprice",
    "bdc",
    "newcar",
    "newcars",
)
REJECTED_EMAIL_TOKENS = (
    "service",
    "parts",
    "collision",
    "bodyshop",
    "body-shop",
    "finance",
    "accounting",
    "payroll",
    "career",
    "careers",
    "recruit",
    "hr",
    "hiring",
    "warranty",
    "support",
    "help",
    "privacy",
    "detail",
    "rental",
    "leasing",
)


def _truthy_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _guessed_dealer_emails_enabled() -> bool:
    if _truthy_env("OTDZEN_DISABLE_GUESSED_DEALER_EMAILS", False):
        return False
    return True


def _int_env(name: str, default: int, minimum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(int(raw), minimum)
    except ValueError:
        return default


def _search_timeout_seconds() -> int:
    return _int_env("OTDZEN_DISCOVERY_HTTP_TIMEOUT_SECONDS", 3, 1)


def _search_result_limit() -> int:
    return min(_int_env("OTDZEN_PUBLIC_WEB_SEARCH_RESULT_LIMIT", 6, 1), 20)


def _public_web_discovery_budget_seconds() -> int:
    return _int_env("OTDZEN_PUBLIC_WEB_DISCOVERY_BUDGET_SECONDS", 18, 5)


def _public_web_slow_result_limit() -> int:
    return _int_env("OTDZEN_PUBLIC_WEB_SLOW_RESULT_LIMIT", 2, 0)


def _public_web_contact_path_limit() -> int:
    return min(
        _int_env("OTDZEN_PUBLIC_WEB_CONTACT_PATH_LIMIT", 1, 0),
        len(COMMON_CONTACT_PATHS),
    )


def _normalize_text(value: str | None) -> str:
    return " ".join((value or "").strip().split())


def _dedupe_text_items(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = _normalize_text(value)
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(normalized)
    return deduped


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


def _brand_tokens(value: str | None) -> list[str]:
    normalized = re.sub(r"[^a-z0-9]+", " ", (value or "").strip().lower())
    return [token for token in normalized.split() if token]


def _contains_token_sequence(tokens: list[str], sequence: list[str]) -> bool:
    if not tokens or not sequence or len(sequence) > len(tokens):
        return False
    for start in range(len(tokens) - len(sequence) + 1):
        if tokens[start : start + len(sequence)] == sequence:
            return True
    return False


def _text_matches_make(value: str | None, make: str | None) -> bool:
    value_tokens = _brand_tokens(value)
    make_tokens = _brand_tokens(make)
    if not value_tokens or not make_tokens:
        return False
    return _contains_token_sequence(
        value_tokens, make_tokens
    ) or _contains_token_sequence(make_tokens, value_tokens)


def _clean_html_text(value: str | None) -> str:
    text = html.unescape(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())


def _flatten_json_ld(value: object) -> list[dict[str, object]]:
    objects: list[dict[str, object]] = []
    if isinstance(value, dict):
        objects.append(value)
        if isinstance(value.get("@graph"), list):
            for item in value["@graph"]:
                objects.extend(_flatten_json_ld(item))
    elif isinstance(value, list):
        for item in value:
            objects.extend(_flatten_json_ld(item))
    return objects


def _extract_json_ld_blocks(page_html: str) -> list[dict[str, object]]:
    blocks: list[dict[str, object]] = []
    for match in re.finditer(
        r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(?P<json>.*?)</script>",
        page_html,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        raw_json = html.unescape(match.group("json")).strip()
        if not raw_json:
            continue
        try:
            blocks.extend(_flatten_json_ld(json.loads(raw_json)))
        except json.JSONDecodeError:
            continue
    return blocks


def _extract_emails(page_html: str) -> list[str]:
    matches = re.findall(
        r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}",
        html.unescape(page_html),
        flags=re.IGNORECASE,
    )
    unique_emails: list[str] = []
    seen: set[str] = set()
    for match in matches:
        normalized = _normalize_email(match)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique_emails.append(normalized)
    return unique_emails


def _extract_location_from_text(
    text: str, *, state_code: str, state_name: str
) -> tuple[str | None, str | None]:
    normalized = _clean_html_text(text)
    if not normalized:
        return None, None

    for token in (state_code, state_name):
        if not token:
            continue
        preposition_pattern = re.compile(
            rf"\bin\s+([A-Z][A-Za-z .'\-]+?),\s*{re.escape(token)}\b",
            flags=re.IGNORECASE,
        )
        match = preposition_pattern.search(normalized)
        if match:
            city = _normalize_text(match.group(1))
            if city:
                return city, state_code
        pattern = re.compile(
            rf"([A-Z][A-Za-z .'\-]+?),\s*{re.escape(token)}\b", flags=re.IGNORECASE
        )
        candidates = [
            _normalize_text(match.group(1))
            for match in pattern.finditer(normalized)
            if _normalize_text(match.group(1))
        ]
        filtered = [
            _sanitize_location_candidate(candidate)
            for candidate in candidates
            if _sanitize_location_candidate(candidate)
        ]
        if filtered:
            return filtered[-1], state_code
        if candidates:
            return _sanitize_location_candidate(candidates[-1]) or candidates[
                -1
            ], state_code
    return None, None


def _slug_to_title(value: str | None) -> str | None:
    cleaned = re.sub(r"[^a-z]+", " ", (value or "").strip().lower())
    tokens = [token for token in cleaned.split() if token]
    if not tokens:
        return None
    return " ".join(token.capitalize() for token in tokens)


def _extract_city_from_rooftop_name(name: str | None, make: str | None) -> str | None:
    cleaned = _normalize_text(name)
    if not cleaned:
        return None

    of_match = re.search(r"\bof\s+([A-Za-z .'\-]+)$", cleaned, flags=re.IGNORECASE)
    if of_match:
        return _sanitize_location_candidate(of_match.group(1))

    make_tokens = _brand_tokens(make)
    name_tokens = cleaned.split()
    lowered_name_tokens = [token.lower() for token in name_tokens]
    if make_tokens and len(lowered_name_tokens) >= len(make_tokens):
        for start in range(len(lowered_name_tokens) - len(make_tokens) + 1):
            if lowered_name_tokens[start : start + len(make_tokens)] != make_tokens:
                continue
            prefix_tokens = name_tokens[:start]
            if len(prefix_tokens) >= 2:
                candidate = _sanitize_location_candidate(" ".join(prefix_tokens))
                if candidate:
                    return candidate
    return None


def _extract_city_from_domain(domain: str | None, make: str | None) -> str | None:
    normalized_domain = _normalize_domain(domain)
    if not normalized_domain:
        return None

    host_label = normalized_domain.split(".", 1)[0]
    host_label = re.sub(r"[^a-z0-9]+", "", host_label.lower())
    if not host_label:
        return None

    make_slug = "".join(_brand_tokens(make))
    if not make_slug:
        return None

    match = re.search(rf"{re.escape(make_slug)}(?:cars?)?of([a-z]+)$", host_label)
    if match:
        return _slug_to_title(match.group(1))

    match = re.search(rf"{re.escape(make_slug)}([a-z]+)$", host_label)
    if match:
        return _slug_to_title(match.group(1))

    match = re.search(rf"([a-z]+){re.escape(make_slug)}$", host_label)
    if match:
        return _slug_to_title(match.group(1))

    return None


def _prefer_email(emails: list[str], domain: str) -> str | None:
    if not emails:
        return None

    filtered_emails = []
    for email_value in emails:
        host = email_value.split("@", 1)[1] if "@" in email_value else ""
        if any(host.endswith(pattern) for pattern in UNWANTED_EMAIL_HOST_PATTERNS):
            continue
        if any(host.endswith(suffix) for suffix in UNWANTED_EMAIL_SUFFIXES):
            continue
        mailbox = email_value.split("@", 1)[0]
        if any(token in mailbox for token in REJECTED_EMAIL_TOKENS):
            continue
        filtered_emails.append(email_value)
    if not filtered_emails:
        return None

    def rank(email_value: str) -> tuple[int, int, int, str]:
        mailbox = email_value.split("@", 1)[0]
        host = email_value.split("@", 1)[1] if "@" in email_value else ""
        preferred_mailbox = any(token in mailbox for token in PREFERRED_EMAIL_TOKENS)
        same_domain = (
            host == domain or host.endswith(f".{domain}") or domain.endswith(f".{host}")
        )
        unwanted = any(
            email_value.startswith(prefix) for prefix in UNWANTED_EMAIL_PREFIXES
        )
        return (
            0 if preferred_mailbox else 1,
            0 if same_domain else 1,
            1 if unwanted else 0,
            email_value,
        )

    return sorted(filtered_emails, key=rank)[0]


def _sanitize_location_candidate(value: str | None) -> str | None:
    cleaned = _normalize_text(value)
    if not cleaned:
        return None
    cleaned = re.sub(r"^in\s+", "", cleaned, flags=re.IGNORECASE)
    if "-" in cleaned:
        cleaned = _normalize_text(cleaned.split("-")[-1])
    if any(
        noisy_term in cleaned.lower()
        for noisy_term in (
            "dealer",
            "dealership",
            "service",
            "used",
            "certified",
            "visit",
            "serving",
            "near",
        )
    ):
        stripped = re.split(
            r"\b(?:dealer|dealership|service|used|certified|visit|serving|near)\b",
            cleaned,
            flags=re.IGNORECASE,
        )[-1]
        cleaned = _normalize_text(stripped)
    cleaned = cleaned.strip(" -|,")
    return cleaned or None


def _looks_like_directory_host(domain: str) -> bool:
    return any(pattern in domain for pattern in DIRECTORY_HOST_PATTERNS)


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    snippet: str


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
    async def discover_for_request(
        self,
        request: VehicleRequest,
        db: AsyncSession,
        *,
        max_dealers: int | None = None,
    ) -> list[Dealer]:
        if _truthy_env("OTDZEN_DISABLE_DEALER_DISCOVERY", False):
            return []

        purchase_state = _normalize_text(request.purchase_state).upper()
        if len(purchase_state) != 2:
            return []

        state_name = us_state_name(purchase_state) or purchase_state
        discovered_limit = min(_int_env("OTDZEN_MAX_DISCOVERED_DEALERS", 20, 1), 40)
        if max_dealers is not None:
            discovered_limit = max(1, min(discovered_limit, int(max_dealers)))
        candidates: list[DiscoveredDealerCandidate] = []

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if api_key and _truthy_env("OTDZEN_ENABLE_AI_DEALER_DISCOVERY", True):
            candidates = await self._discover_with_openai(
                request=request,
                state_name=state_name,
                api_key=api_key,
                max_dealers=discovered_limit,
            )

        if not candidates:
            candidates = await self._discover_with_public_web(
                request=request,
                purchase_state=purchase_state,
                state_name=state_name,
                max_dealers=discovered_limit,
            )

        if not candidates:
            return []

        return await self._upsert_candidates(
            request=request, db=db, candidates=candidates[:discovered_limit]
        )

    async def _discover_with_openai(
        self,
        *,
        request: VehicleRequest,
        state_name: str,
        api_key: str,
        max_dealers: int,
    ) -> list[DiscoveredDealerCandidate]:
        client = AsyncOpenAI(api_key=api_key)
        preferred_city = _normalize_text(getattr(request, "search_city", None))
        local_market_instruction = ""
        if preferred_city:
            local_market_instruction = (
                f" Prioritize rooftops in or near {preferred_city}, {state_name} within about "
                f"{request.radius_miles} miles before considering the wider state roster."
            )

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
                            f"Find dealerships for the requested make in the purchase state.{local_market_instruction} "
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
                            f"Preferred local market center: {preferred_city or 'none'}\n"
                            f"Search radius: {request.radius_miles} miles\n"
                            "Discover official dealership rooftops that should be contacted for a quote request."
                        ),
                    },
                ],
            )
        except Exception:
            logger.exception("AI dealer discovery failed for request %s", request.id)
            return []

        parsed = response.output_parsed
        if parsed is None:
            return []
        return parsed.dealers[:max_dealers]

    async def _upsert_candidates(
        self,
        *,
        request: VehicleRequest,
        db: AsyncSession,
        candidates: list[DiscoveredDealerCandidate],
    ) -> list[Dealer]:
        discovered: list[Dealer] = []
        seen_keys: set[tuple[str, str]] = set()

        valid_candidates = []
        domains_to_check: set[str] = set()
        emails_to_check: set[str] = set()

        for candidate in candidates:
            normalized_domain = _normalize_domain(candidate.primary_domain)
            normalized_email = _normalize_email(candidate.contact_email)
            normalized_state = _normalize_text(candidate.state).upper()
            rooftop_name = _normalize_text(candidate.rooftop_name)
            city = _normalize_text(candidate.city)
            contact_name = _normalize_text(candidate.contact_name) or None
            group_name = _normalize_text(candidate.group_name) or rooftop_name

            if (
                not normalized_domain
                or not normalized_email
                or len(normalized_state) != 2
                or not rooftop_name
                or not city
            ):
                continue

            dedupe_key = (normalized_domain, normalized_email)
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)

            domains_to_check.add(normalized_domain)
            emails_to_check.add(normalized_email)

            valid_candidates.append(
                {
                    "normalized_domain": normalized_domain,
                    "normalized_email": normalized_email,
                    "normalized_state": normalized_state,
                    "rooftop_name": rooftop_name,
                    "city": city,
                    "contact_name": contact_name,
                    "group_name": group_name,
                }
            )

        existing_dealers: list[Dealer] = []
        if domains_to_check or emails_to_check:
            conditions = []
            if domains_to_check:
                conditions.append(
                    func.lower(Dealer.primary_domain).in_(domains_to_check)
                )
            if emails_to_check:
                conditions.append(func.lower(Dealer.contact_email).in_(emails_to_check))

            query = select(Dealer).where(or_(*conditions))
            result = await db.execute(query)
            existing_dealers = list(result.scalars().all())

        dealers_by_domain = {
            d.primary_domain.lower(): d
            for d in existing_dealers
            if getattr(d, "primary_domain", None)
        }
        dealers_by_email = {
            d.contact_email.lower(): d
            for d in existing_dealers
            if getattr(d, "contact_email", None)
        }

        for vc in valid_candidates:
            normalized_domain = vc["normalized_domain"]
            normalized_email = vc["normalized_email"]
            rooftop_name = vc["rooftop_name"]
            group_name = vc["group_name"]
            normalized_state = vc["normalized_state"]
            city = vc["city"]
            contact_name = vc["contact_name"]

            dealer = dealers_by_domain.get(normalized_domain) or dealers_by_email.get(
                normalized_email
            )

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
                dealer.franchise_brand = (
                    _normalize_text(request.make) or dealer.franchise_brand
                )
                dealer.primary_domain = normalized_domain or dealer.primary_domain
                dealer.contact_name = contact_name or dealer.contact_name
                dealer.contact_email = normalized_email or dealer.contact_email
                dealer.active = True
                dealer.response_score = max(float(dealer.response_score or 0.0), 0.35)

            # Update cache to ensure deduplication within the loop batch
            if dealer.primary_domain:
                dealers_by_domain[dealer.primary_domain.lower()] = dealer
            if dealer.contact_email:
                dealers_by_email[dealer.contact_email.lower()] = dealer

            await db.flush()
            discovered.append(dealer)

        return discovered

    async def _discover_with_public_web(
        self,
        *,
        request: VehicleRequest,
        purchase_state: str,
        state_name: str,
        max_dealers: int,
    ) -> list[DiscoveredDealerCandidate]:
        discovered: list[DiscoveredDealerCandidate] = []
        attempted_domains: set[str] = set()
        deadline = (
            asyncio.get_running_loop().time() + _public_web_discovery_budget_seconds()
        )
        search_result_limit = _search_result_limit()
        slow_result_limit = _public_web_slow_result_limit()
        preferred_city = _normalize_text(getattr(request, "search_city", None))
        queries: list[str] = []
        if preferred_city:
            queries.extend(
                [
                    f"{request.make} dealer {preferred_city} {state_name}",
                    f"{request.make} dealership near {preferred_city} {state_name}",
                    f"{request.make} internet sales {preferred_city} {state_name}",
                ]
            )
        queries.extend(
            [
                f"{request.make} dealer {state_name}",
                f"{request.make} dealership {state_name}",
                f"{request.make} internet sales {state_name}",
            ]
        )
        queries = _dedupe_text_items(queries)

        for query in queries:
            remaining_budget = deadline - asyncio.get_running_loop().time()
            if remaining_budget <= 0:
                logger.info(
                    "Public web dealer discovery hit its time budget for request %s after %s candidates",
                    request.id,
                    len(discovered),
                )
                break
            try:
                results = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._duckduckgo_search_sync, query, search_result_limit
                    ),
                    timeout=min(float(_search_timeout_seconds() + 2), remaining_budget),
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "Public web dealer discovery search timed out for query %s", query
                )
            except Exception:
                logger.exception(
                    "Public web dealer discovery search failed for query %s", query
                )
                continue

            remaining = max_dealers - len(discovered)
            if remaining <= 0:
                return discovered

            unresolved_results: list[tuple[str, SearchResult]] = []
            for result in results:
                normalized_domain = _normalize_domain(result.url)
                if (
                    not normalized_domain
                    or normalized_domain in attempted_domains
                    or _looks_like_directory_host(normalized_domain)
                ):
                    continue
                attempted_domains.add(normalized_domain)
                quick_candidate = self._candidate_from_search_result_quick(
                    result,
                    request.make,
                    purchase_state,
                    state_name,
                )
                if quick_candidate is not None:
                    discovered.append(quick_candidate)
                    if len(discovered) >= max_dealers:
                        return discovered
                    continue
                unresolved_results.append((normalized_domain, result))
                if len(unresolved_results) >= max(remaining, slow_result_limit):
                    break

            if slow_result_limit <= 0:
                continue

            for normalized_domain, result in unresolved_results[
                : min(slow_result_limit, remaining)
            ]:
                remaining_budget = deadline - asyncio.get_running_loop().time()
                if remaining_budget <= 0:
                    logger.info(
                        "Public web dealer discovery stopped before slow scrape due to time budget for request %s",
                        request.id,
                    )
                    return discovered
                try:
                    candidate_result = await asyncio.wait_for(
                        asyncio.to_thread(
                            self._candidate_from_search_result_sync,
                            result,
                            request.make,
                            purchase_state,
                            state_name,
                        ),
                        timeout=min(
                            float(
                                max(_search_timeout_seconds(), 1)
                                * (2 + _public_web_contact_path_limit())
                            ),
                            remaining_budget,
                        ),
                    )
                except asyncio.TimeoutError:
                    logger.warning(
                        "Public web dealer discovery timed out scraping %s for request %s",
                        normalized_domain,
                        request.id,
                    )
                    continue
                except Exception:
                    logger.exception(
                        "Public web dealer discovery failed while scraping %s for request %s",
                        normalized_domain,
                        request.id,
                    )
                    continue
                if candidate_result is None:
                    continue
                discovered.append(candidate_result)
                if len(discovered) >= max_dealers:
                    return discovered

        return discovered

    def _duckduckgo_search_sync(self, query: str, limit: int) -> list[SearchResult]:
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(
            {"q": query}
        )
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(
            request, timeout=_search_timeout_seconds()
        ) as response:
            html_body = response.read().decode("utf-8", errors="replace")
        results: list[SearchResult] = []
        seen_urls: set[str] = set()

        pattern = re.compile(
            r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>(?P<body>.*?)(?=<a[^>]+class="result__a"|$)',
            flags=re.IGNORECASE | re.DOTALL,
        )
        for match in pattern.finditer(html_body):
            raw_url = html.unescape(match.group("href"))
            resolved_url = self._unwrap_duckduckgo_url(raw_url)
            if not resolved_url or resolved_url in seen_urls:
                continue
            seen_urls.add(resolved_url)
            title = _clean_html_text(match.group("title"))
            body = match.group("body")
            snippet_match = re.search(
                r'class="result__snippet"[^>]*>(?P<snippet>.*?)</',
                body,
                flags=re.IGNORECASE | re.DOTALL,
            )
            snippet = _clean_html_text(
                snippet_match.group("snippet") if snippet_match else ""
            )
            results.append(SearchResult(url=resolved_url, title=title, snippet=snippet))
            if len(results) >= limit:
                break
        return results

    def _candidate_from_search_result_sync(
        self,
        result: SearchResult,
        make: str,
        purchase_state: str,
        state_name: str,
    ) -> DiscoveredDealerCandidate | None:
        quick_candidate = self._candidate_from_search_result_quick(
            result, make, purchase_state, state_name
        )
        if quick_candidate is not None:
            return quick_candidate

        parsed_result_url = urlparse(
            result.url if "://" in result.url else f"https://{result.url}"
        )
        domain = _normalize_domain(parsed_result_url.netloc or parsed_result_url.path)
        if not domain:
            return None

        site_name = self._name_from_text(result.title, make)
        city, state = _extract_location_from_text(
            " ".join(filter(None, [result.title, result.snippet])),
            state_code=purchase_state,
            state_name=state_name,
        )
        if city is None and site_name:
            city = _extract_city_from_rooftop_name(site_name, make)
            if city:
                state = purchase_state
        if city is None:
            city = _extract_city_from_domain(domain, make)
            if city:
                state = purchase_state
        primary_urls = [f"https://{domain}/"]
        if parsed_result_url.path and parsed_result_url.path != "/":
            primary_urls.insert(0, result.url)

        emails: list[str] = []
        seen_pages: set[str] = set()
        fetched_primary_page = False

        for page_url in primary_urls:
            if page_url in seen_pages:
                continue
            seen_pages.add(page_url)
            try:
                page_html = self._fetch_text(page_url)
            except Exception:
                continue
            fetched_primary_page = True

            title_match = re.search(
                r"<title[^>]*>(?P<title>.*?)</title>",
                page_html,
                flags=re.IGNORECASE | re.DOTALL,
            )
            page_title = _clean_html_text(
                title_match.group("title") if title_match else ""
            )
            for block in _extract_json_ld_blocks(page_html):
                candidate = self._candidate_from_json_ld(
                    block,
                    domain=domain,
                    make=make,
                    purchase_state=purchase_state,
                )
                if candidate is None:
                    continue
                return candidate

            if site_name is None:
                site_name = self._name_from_text(page_title or result.title, make)
            if city is None or state is None:
                city, state = _extract_location_from_text(
                    " ".join(
                        filter(
                            None,
                            [
                                page_title,
                                result.title,
                                result.snippet,
                                page_html[:3000],
                            ],
                        )
                    ),
                    state_code=purchase_state,
                    state_name=state_name,
                )
            if city is None and site_name:
                city = _extract_city_from_rooftop_name(site_name, make)
                if city:
                    state = purchase_state
            emails.extend(_extract_emails(page_html))

        preferred_email = _prefer_email(emails, domain)
        has_department_email = bool(
            preferred_email
            and any(
                token in preferred_email.split("@", 1)[0]
                for token in PREFERRED_EMAIL_TOKENS
            )
        )

        if fetched_primary_page and not has_department_email:
            for path in COMMON_CONTACT_PATHS[: _public_web_contact_path_limit()]:
                page_url = f"https://{domain}{path}"
                if page_url in seen_pages:
                    continue
                seen_pages.add(page_url)
                try:
                    page_html = self._fetch_text(page_url)
                except Exception:
                    continue

                for block in _extract_json_ld_blocks(page_html):
                    candidate = self._candidate_from_json_ld(
                        block,
                        domain=domain,
                        make=make,
                        purchase_state=purchase_state,
                    )
                    if candidate is None:
                        continue
                    return candidate

                if city is None or state is None:
                    city, state = _extract_location_from_text(
                        page_html[:3000],
                        state_code=purchase_state,
                        state_name=state_name,
                    )
                if city is None and site_name:
                    city = _extract_city_from_rooftop_name(site_name, make)
                    if city:
                        state = purchase_state
                emails.extend(_extract_emails(page_html))
                preferred_email = _prefer_email(emails, domain)
                if preferred_email and any(
                    token in preferred_email.split("@", 1)[0]
                    for token in PREFERRED_EMAIL_TOKENS
                ):
                    has_department_email = True
                    break

        preferred_email = _prefer_email(emails, domain)
        if not preferred_email and _guessed_dealer_emails_enabled():
            preferred_email = self._guess_contact_email(domain)
        elif (
            preferred_email
            and not any(
                token in preferred_email.split("@", 1)[0]
                for token in PREFERRED_EMAIL_TOKENS
            )
            and _guessed_dealer_emails_enabled()
        ):
            preferred_email = self._guess_contact_email(domain) or preferred_email
        if (
            not preferred_email
            or not site_name
            or not city
            or state != purchase_state
            or not _text_matches_make(site_name, make)
        ):
            return None

        return DiscoveredDealerCandidate(
            rooftop_name=site_name,
            city=city,
            state=state,
            primary_domain=domain,
            contact_email=preferred_email,
        )

    def _candidate_from_search_result_quick(
        self,
        result: SearchResult,
        make: str,
        purchase_state: str,
        state_name: str,
    ) -> DiscoveredDealerCandidate | None:
        parsed_result_url = urlparse(
            result.url if "://" in result.url else f"https://{result.url}"
        )
        domain = _normalize_domain(parsed_result_url.netloc or parsed_result_url.path)
        if not domain:
            return None

        site_name = self._name_from_text(result.title, make)
        city, state = _extract_location_from_text(
            " ".join(filter(None, [result.title, result.snippet])),
            state_code=purchase_state,
            state_name=state_name,
        )
        if city is None and site_name:
            city = _extract_city_from_rooftop_name(site_name, make)
            if city:
                state = purchase_state
        if city is None:
            city = _extract_city_from_domain(domain, make)
            if city:
                state = purchase_state

        guessed_email = (
            self._guess_contact_email(domain)
            if _guessed_dealer_emails_enabled()
            else None
        )
        if (
            not guessed_email
            or not site_name
            or not city
            or state != purchase_state
            or not _text_matches_make(site_name, make)
        ):
            return None

        return DiscoveredDealerCandidate(
            rooftop_name=site_name,
            city=city,
            state=state,
            primary_domain=domain,
            contact_email=guessed_email,
        )

    def _candidate_from_json_ld(
        self,
        block: dict[str, object],
        *,
        domain: str,
        make: str,
        purchase_state: str,
    ) -> DiscoveredDealerCandidate | None:
        raw_type = block.get("@type")
        type_values = (
            [raw_type]
            if isinstance(raw_type, str)
            else raw_type
            if isinstance(raw_type, list)
            else []
        )
        normalized_types = {
            _normalize_text(str(value)).lower() for value in type_values if value
        }
        supported = any(
            type_name in normalized_types
            for type_name in {
                "autodealer",
                "automotivebusiness",
                "localbusiness",
                "store",
                "organization",
            }
        )
        if not supported:
            return None

        name = _normalize_text(str(block.get("name") or ""))
        if not _text_matches_make(name, make):
            return None

        address = block.get("address")
        city = None
        state = None
        if isinstance(address, dict):
            city = _normalize_text(str(address.get("addressLocality") or ""))
            state = _normalize_text(str(address.get("addressRegion") or "")).upper()

        email_value = _normalize_email(str(block.get("email") or ""))
        if not email_value:
            emails = _extract_emails(json.dumps(block))
            email_value = _prefer_email(emails, domain)

        if not city or state != purchase_state or not email_value:
            return None

        return DiscoveredDealerCandidate(
            rooftop_name=name,
            city=city,
            state=state,
            primary_domain=domain,
            contact_email=email_value,
        )

    def _unwrap_duckduckgo_url(self, value: str) -> str:
        normalized = html.unescape(value or "")
        if normalized.startswith("//"):
            normalized = f"https:{normalized}"
        parsed = urllib.parse.urlparse(normalized)
        if "duckduckgo.com" in parsed.netloc and parsed.path == "/y.js":
            ad_domain = urllib.parse.parse_qs(parsed.query).get("ad_domain", [""])[0]
            if ad_domain:
                return f"https://{ad_domain}"
        if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
            redirect_target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
            if redirect_target:
                return urllib.parse.unquote(redirect_target)
        return normalized

    def _name_from_text(self, text: str, make: str) -> str | None:
        cleaned = _normalize_text(text)
        if not cleaned:
            return None
        cleaned = re.sub(r"^welcome to\s+", "", cleaned, flags=re.IGNORECASE)
        for segment in re.split(r"\s[\|\-]\s", cleaned):
            if _text_matches_make(segment, make) and "dealer" not in segment.lower():
                return segment
        primary = re.split(r"\s[\|\-]\s", cleaned, maxsplit=1)[0]
        if _text_matches_make(primary, make):
            return primary
        return cleaned if _text_matches_make(cleaned, make) else None

    def _guess_contact_email(self, domain: str) -> str | None:
        normalized_domain = _normalize_domain(domain)
        if not normalized_domain or _looks_like_directory_host(normalized_domain):
            return None
        return f"{GUESSED_EMAIL_ALIASES[0]}@{normalized_domain}"

    def _fetch_text(self, url: str) -> str:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": SEARCH_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(
            request, timeout=_search_timeout_seconds()
        ) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, errors="replace")


dealer_discovery_service = DealerDiscoveryService()
