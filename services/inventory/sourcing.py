from __future__ import annotations

import html
import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from statistics import median
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.local_market import approximate_city_distance_miles, cities_share_local_market, normalize_market_city
from packages.core.time import utc_now
from packages.core.us_states import approximate_state_distance_miles, normalize_us_state_code
from packages.db.models import (
    Buyer,
    Dealer,
    DealerDomainPolicy,
    InventorySnapshot,
    InventorySource,
    InventoryUnit,
    SourcingJob,
    VehicleRequest,
)
from services.orchestrator.inventory import inventory_unit_matches_request


VIN_PATTERN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b", re.IGNORECASE)
MONEY_PATTERN = re.compile(r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?|[0-9]{4,7}(?:\.[0-9]{2})?)")
STOCK_PATTERNS = (
    re.compile(r"\bStock(?:\s*(?:Number|No\.?|#))?\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{2,24})\b", re.IGNORECASE),
    re.compile(r"\bSKU\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{2,24})\b", re.IGNORECASE),
)
KNOWN_MAKES = (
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
    "Lincoln",
    "Mazda",
    "Mercedes-Benz",
    "Nissan",
    "Ram",
    "Subaru",
    "Toyota",
    "Volkswagen",
    "Volvo",
)


class VinValidationResult(BaseModel):
    vin: str | None
    valid: bool
    reasons: list[str] = Field(default_factory=list)
    decoded_payload: dict[str, Any] = Field(default_factory=dict)


class DealerVdpExtraction(BaseModel):
    page_title: str | None = None
    canonical_url: str | None = None
    dealer_name: str | None = None
    vin: str | None = None
    stock_number: str | None = None
    stock_number_candidates: list[str] = Field(default_factory=list)
    condition: str = "unknown"
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    msrp: float | None = None
    advertised_price: float | None = None
    dealer_discount: float | None = None
    incentives_total: float | None = None
    doc_fee: float | None = None
    availability_status: str = "unknown"
    disclaimer_text: str | None = None
    contact_form_present: bool = False
    raw_values: dict[str, Any] = Field(default_factory=dict)
    conflict_flags: list[str] = Field(default_factory=list)
    extraction_confidence: float = 0.0


@dataclass(frozen=True)
class InventoryCandidateSnapshot:
    source_type: str
    provider_name: str
    source_url: str
    dealer_id: int | None = None
    inventory_unit_id: int | None = None
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    condition: str = "new"
    vin: str | None = None
    stock_number: str | None = None
    msrp: float | None = None
    advertised_price: float | None = None
    dealer_discount: float | None = None
    incentives_total: float | None = None
    doc_fee: float | None = None
    availability_status: str = "unknown"
    drivetrain: str | None = None
    engine: str | None = None
    transmission: str | None = None
    observed_at: datetime | None = None
    raw_payload: dict[str, Any] | None = None
    extraction_confidence: float = 0.0
    conflict_flags: list[str] | None = None
    domain: str | None = None


class NhtsaVpicClient:
    _transliteration = {
        "A": 1,
        "B": 2,
        "C": 3,
        "D": 4,
        "E": 5,
        "F": 6,
        "G": 7,
        "H": 8,
        "J": 1,
        "K": 2,
        "L": 3,
        "M": 4,
        "N": 5,
        "P": 7,
        "R": 9,
        "S": 2,
        "T": 3,
        "U": 4,
        "V": 5,
        "W": 6,
        "X": 7,
        "Y": 8,
        "Z": 9,
    }
    _weights = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]

    def normalize_vin(self, value: str | None) -> str | None:
        normalized = re.sub(r"[^A-Za-z0-9]", "", value or "").upper()
        return normalized or None

    def validate_vin(self, value: str | None) -> VinValidationResult:
        vin = self.normalize_vin(value)
        if not vin:
            return VinValidationResult(vin=None, valid=False, reasons=["missing_vin"])
        if len(vin) != 17:
            return VinValidationResult(vin=vin, valid=False, reasons=["vin_must_be_17_characters"])
        if re.search(r"[IOQ]", vin):
            return VinValidationResult(vin=vin, valid=False, reasons=["vin_contains_invalid_character"])
        expected = self._expected_check_digit(vin)
        if expected is not None and vin[8] != expected:
            return VinValidationResult(vin=vin, valid=False, reasons=["vin_check_digit_mismatch"])
        return VinValidationResult(vin=vin, valid=True, reasons=["vin_syntax_valid"])

    def _expected_check_digit(self, vin: str) -> str | None:
        total = 0
        for character, weight in zip(vin, self._weights):
            if character.isdigit():
                value = int(character)
            else:
                value = self._transliteration.get(character)
                if value is None:
                    return None
            total += value * weight
        remainder = total % 11
        return "X" if remainder == 10 else str(remainder)


class DealerVdpExtractor:
    def extract_from_html(self, html_text: str, *, source_url: str | None = None) -> DealerVdpExtraction:
        title = self._extract_title(html_text)
        canonical_url = self._extract_canonical(html_text) or source_url
        text = self._visible_text(html_text)
        json_ld_objects = self._extract_json_ld(html_text)
        vehicle_json = self._find_vehicle_json(json_ld_objects)

        vin_candidates = [match.group(0).upper() for match in VIN_PATTERN.finditer(text)]
        json_vin = self._first_string(vehicle_json, "vehicleIdentificationNumber", "vin")
        if json_vin:
            vin_candidates.insert(0, json_vin.upper())
        unique_vins = list(dict.fromkeys(vin_candidates))

        stock_candidates = self._extract_stock_candidates(text)
        json_stock = self._first_string(vehicle_json, "sku", "stockNumber", "stock_number")
        if json_stock:
            stock_candidates.insert(0, json_stock.strip())
        stock_candidates = list(dict.fromkeys(stock_candidates))

        condition = self._extract_condition(text, vehicle_json)
        year, make, model, trim = self._extract_identity(title=title, text=text, vehicle_json=vehicle_json)
        msrp = self._money_after_labels(text, ("MSRP", "Manufacturer Suggested Retail Price"))
        advertised_price = self._extract_advertised_price(text, vehicle_json)
        dealer_discount = self._money_after_labels(text, ("Dealer Discount", "Dealer Savings", "Discount"))
        incentives_total = self._money_after_labels(text, ("Customer Cash", "Bonus Cash", "Incentives", "Rebates"))
        doc_fee = self._money_after_labels(text, ("Doc Fee", "Documentation Fee", "Dealer Documentation Fee"))
        disclaimer = self._extract_disclaimer(text)
        availability = self._extract_availability(text)

        conflict_flags: list[str] = []
        if len(unique_vins) > 1:
            conflict_flags.append("conflicting_vins")
        if len(stock_candidates) > 1:
            conflict_flags.append("conflicting_stock_numbers")
        if advertised_price is not None and msrp is not None and advertised_price > msrp * 1.35:
            conflict_flags.append("price_msrp_outlier")

        present_fields = sum(
            1
            for value in [
                unique_vins[0] if unique_vins else None,
                stock_candidates[0] if stock_candidates else None,
                year,
                make,
                model,
                msrp,
                advertised_price,
                doc_fee,
            ]
            if value is not None
        )
        extraction_confidence = min(1.0, 0.2 + present_fields * 0.09 - len(conflict_flags) * 0.15)

        return DealerVdpExtraction(
            page_title=title,
            canonical_url=canonical_url,
            dealer_name=self._extract_dealer_name(text, vehicle_json),
            vin=unique_vins[0] if unique_vins else None,
            stock_number=stock_candidates[0] if stock_candidates else None,
            stock_number_candidates=stock_candidates,
            condition=condition,
            year=year,
            make=make,
            model=model,
            trim=trim,
            msrp=msrp,
            advertised_price=advertised_price,
            dealer_discount=dealer_discount,
            incentives_total=incentives_total,
            doc_fee=doc_fee,
            availability_status=availability,
            disclaimer_text=disclaimer,
            contact_form_present=bool(re.search(r"<form\b|type=[\"'](?:email|tel)[\"']", html_text, re.IGNORECASE)),
            raw_values={
                "title": title,
                "canonical_url": canonical_url,
                "vin_candidates": unique_vins,
                "stock_number_candidates": stock_candidates,
                "json_ld_count": len(json_ld_objects),
            },
            conflict_flags=conflict_flags,
            extraction_confidence=round(max(extraction_confidence, 0.0), 3),
        )

    def _extract_title(self, html_text: str) -> str | None:
        match = re.search(r"<title[^>]*>(.*?)</title>", html_text, flags=re.IGNORECASE | re.DOTALL)
        return self._clean_text(match.group(1)) if match else None

    def _extract_canonical(self, html_text: str) -> str | None:
        match = re.search(
            r"<link[^>]+rel=[\"']canonical[\"'][^>]+href=[\"']([^\"']+)[\"']",
            html_text,
            flags=re.IGNORECASE,
        )
        if match:
            return html.unescape(match.group(1)).strip()
        return None

    def _visible_text(self, html_text: str) -> str:
        without_scripts = re.sub(r"<(script|style)\b.*?</\1>", " ", html_text, flags=re.IGNORECASE | re.DOTALL)
        without_tags = re.sub(r"<[^>]+>", " ", without_scripts)
        return self._clean_text(html.unescape(without_tags)) or ""

    def _clean_text(self, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(html.unescape(value).split())
        return cleaned or None

    def _extract_json_ld(self, html_text: str) -> list[dict[str, Any]]:
        objects: list[dict[str, Any]] = []
        for match in re.finditer(
            r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            html_text,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            raw_json = html.unescape(match.group(1)).strip()
            if not raw_json:
                continue
            try:
                parsed = json.loads(raw_json)
            except json.JSONDecodeError:
                continue
            objects.extend(self._flatten_json_ld(parsed))
        return objects

    def _flatten_json_ld(self, value: Any) -> list[dict[str, Any]]:
        if isinstance(value, list):
            result: list[dict[str, Any]] = []
            for item in value:
                result.extend(self._flatten_json_ld(item))
            return result
        if not isinstance(value, dict):
            return []
        graph = value.get("@graph")
        if isinstance(graph, list):
            return [value, *self._flatten_json_ld(graph)]
        return [value]

    def _find_vehicle_json(self, objects: list[dict[str, Any]]) -> dict[str, Any]:
        for item in objects:
            type_value = item.get("@type")
            type_values = type_value if isinstance(type_value, list) else [type_value]
            normalized_types = {str(value).lower() for value in type_values if value}
            if "vehicle" in normalized_types or "car" in normalized_types or "product" in normalized_types:
                return item
        return objects[0] if objects else {}

    def _first_string(self, source: dict[str, Any], *keys: str) -> str | None:
        for key in keys:
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def _extract_stock_candidates(self, text: str) -> list[str]:
        candidates: list[str] = []
        for pattern in STOCK_PATTERNS:
            for match in pattern.finditer(text):
                candidates.append(match.group(1).strip().upper())
        return list(dict.fromkeys(candidates))

    def _extract_condition(self, text: str, vehicle_json: dict[str, Any]) -> str:
        condition_value = self._first_string(vehicle_json, "itemCondition", "vehicleCondition")
        joined = f"{condition_value or ''} {text[:500]}".lower()
        if "certified pre-owned" in joined or " cpo " in joined:
            return "cpo"
        if "used" in joined or "pre-owned" in joined:
            return "used"
        if "new" in joined:
            return "new"
        return "unknown"

    def _extract_identity(
        self,
        *,
        title: str | None,
        text: str,
        vehicle_json: dict[str, Any],
    ) -> tuple[int | None, str | None, str | None, str | None]:
        year = self._int_value(vehicle_json.get("vehicleModelDate") or vehicle_json.get("modelDate"))
        if year is None:
            year_match = re.search(r"\b(20[2-4][0-9])\b", f"{title or ''} {text[:500]}")
            year = int(year_match.group(1)) if year_match else None

        make = None
        brand = vehicle_json.get("brand")
        if isinstance(brand, dict):
            make = self._first_string(brand, "name")
        elif isinstance(brand, str):
            make = brand.strip()
        make = make or self._match_known_make(f"{title or ''} {text[:500]}")

        model = self._first_string(vehicle_json, "model", "vehicleModel")
        trim = self._first_string(vehicle_json, "vehicleConfiguration", "trim", "name")
        if trim and year and make and model:
            trim = re.sub(rf"^\s*{year}\s+{re.escape(make)}\s+{re.escape(model)}\s*", "", trim, flags=re.IGNORECASE).strip() or trim

        if (not model or not trim) and title and year and make:
            after_make = re.split(re.escape(make), title, maxsplit=1, flags=re.IGNORECASE)
            if len(after_make) > 1:
                tail = re.split(r"\||-| at | for sale", after_make[1], maxsplit=1, flags=re.IGNORECASE)[0]
                tokens = [token for token in re.split(r"\s+", tail.strip()) if token]
                if tokens and not model:
                    model = " ".join(tokens[:2 if len(tokens) >= 2 and tokens[1].isdigit() else 1])
                if tokens and not trim:
                    consumed = len(model.split()) if model else 1
                    trim = " ".join(tokens[consumed:]) or None

        return year, make, model, trim

    def _int_value(self, value: Any) -> int | None:
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
        return None

    def _match_known_make(self, text: str) -> str | None:
        for make in KNOWN_MAKES:
            if re.search(rf"\b{re.escape(make)}\b", text, flags=re.IGNORECASE):
                return make
        return None

    def _extract_advertised_price(self, text: str, vehicle_json: dict[str, Any]) -> float | None:
        offers = vehicle_json.get("offers")
        if isinstance(offers, dict):
            price = self._float_value(offers.get("price"))
            if price is not None:
                return price
        for label in ("Internet Price", "Sale Price", "Selling Price", "Advertised Price", "Dealer Price", "Our Price"):
            price = self._money_after_labels(text, (label,))
            if price is not None:
                return price
        return None

    def _money_after_labels(self, text: str, labels: tuple[str, ...]) -> float | None:
        for label in labels:
            pattern = _get_money_after_label_pattern(label)
            for match in pattern.finditer(text):
                money_match = MONEY_PATTERN.search(text[match.end() : match.end() + 80])
                if money_match:
                    return self._float_value(money_match.group(1))
        return None

    def _float_value(self, value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, (int, float)):
            number = float(value)
            return number if number > 0 else None
        text = re.sub(r"[^0-9.]", "", str(value))
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
        return number if number > 0 else None

    def _extract_disclaimer(self, text: str) -> str | None:
        patterns = (
            r"prices? (?:and )?availability (?:are )?subject to change[^.]*\.",
            r"price excludes? tax[^.]*\.",
            r"tax(?:es)?, title, (?:and )?license[^.]*\.",
            r"documentation fee[^.]*\.",
        )
        snippets = []
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                snippets.append(match.group(0).strip())
        return " ".join(dict.fromkeys(snippets))[:1000] or None

    def _extract_availability(self, text: str) -> str:
        lowered = text.lower()
        if "sold order" in lowered:
            return "sold_order"
        if "in transit" in lowered or "in-transit" in lowered:
            return "in_transit"
        if "allocated" in lowered:
            return "allocated"
        if "available" in lowered or "in stock" in lowered:
            return "available"
        return "unknown"

    def _extract_dealer_name(self, text: str, vehicle_json: dict[str, Any]) -> str | None:
        seller = vehicle_json.get("seller")
        if isinstance(seller, dict):
            return self._first_string(seller, "name")
        match = re.search(r"\b([A-Z][A-Za-z0-9&' -]{2,60} (?:Chevrolet|Toyota|Honda|Ford|Lexus|Subaru|Hyundai|Kia|Nissan|GMC|Cadillac))\b", text)
        return match.group(1).strip() if match else None



@lru_cache(maxsize=32)
def _get_money_after_label_pattern(label: str) -> re.Pattern:
    return re.compile(rf"{re.escape(label)}\s*[:\-]?\s*.{{0,40}}?", re.IGNORECASE)

class InventorySourcingService:
    def __init__(self) -> None:
        self.vpic_client = NhtsaVpicClient()
        self.vdp_extractor = DealerVdpExtractor()

    async def ensure_source(
        self,
        db: AsyncSession,
        *,
        source_type: str,
        provider_name: str,
        base_url: str | None = None,
        domain: str | None = None,
        terms_review_status: str = "unknown",
        robots_status: str = "unknown",
        rate_limit_policy_json: dict[str, Any] | None = None,
    ) -> InventorySource:
        result = await db.execute(
            select(InventorySource).where(
                InventorySource.source_type == source_type,
                InventorySource.provider_name == provider_name,
                InventorySource.domain == domain,
            )
        )
        source = result.scalar_one_or_none()
        if source is not None:
            return source
        source = InventorySource(
            source_type=source_type,
            provider_name=provider_name,
            base_url=base_url,
            domain=domain,
            terms_review_status=terms_review_status,
            robots_status=robots_status,
            rate_limit_policy_json=rate_limit_policy_json or {},
            active=True,
        )
        db.add(source)
        await db.flush()
        return source

    async def run_sourcing_job(
        self,
        db: AsyncSession,
        *,
        job: SourcingJob,
        vehicle_request: VehicleRequest,
    ) -> list[InventorySnapshot]:
        plan = job.source_plan_json or {}
        sources = [str(source).strip().lower() for source in plan.get("sources", ["licensed_api"]) if str(source).strip()]
        max_candidates = int(plan.get("max_candidates") or 25)
        new_only = bool(plan.get("new_only", True))
        radius_miles = effective_sourcing_radius_miles(
            plan.get("radius_miles"),
            getattr(vehicle_request, "radius_miles", None),
        )
        eligible_dealer_ids = await self._eligible_dealer_ids_for_request(
            db,
            vehicle_request=vehicle_request,
            radius_miles=radius_miles,
        )

        job.status = "running"
        job.started_at = utc_now()
        await db.flush()

        try:
            candidates: list[InventoryCandidateSnapshot] = []
            if "licensed_api" in sources or "marketcheck" in sources:
                candidates.extend(
                    await self._cached_inventory_candidates(
                        db,
                        vehicle_request=vehicle_request,
                        max_candidates=max_candidates,
                        eligible_dealer_ids=eligible_dealer_ids,
                    )
                )
            if any(source in {"allowlisted_dealer_vdp", "dealer_vdp", "public_vdp"} for source in sources):
                candidates.extend(
                    await self._allowlisted_vdp_candidates(
                        db,
                        vehicle_request=vehicle_request,
                        max_candidates=max_candidates,
                        eligible_dealer_ids=eligible_dealer_ids,
                    )
                )

            created = []
            for candidate in candidates[:max_candidates]:
                if new_only and candidate.condition not in {"new", "unknown"}:
                    continue
                created.append(await self.persist_candidate_snapshot(db, vehicle_request=vehicle_request, candidate=candidate))

            job.status = "completed"
            job.completed_at = utc_now()
            await db.flush()
            return created
        except Exception as exc:
            job.status = "failed"
            job.error_message = str(exc)[:1000]
            job.completed_at = utc_now()
            await db.flush()
            raise

    async def _cached_inventory_candidates(
        self,
        db: AsyncSession,
        *,
        vehicle_request: VehicleRequest,
        max_candidates: int,
        eligible_dealer_ids: set[int] | None,
    ) -> list[InventoryCandidateSnapshot]:
        result = await db.execute(
            select(InventoryUnit)
            .where(InventoryUnit.listing_url.is_not(None))
            .order_by(InventoryUnit.last_seen_at.desc(), InventoryUnit.id.desc())
            .limit(max_candidates * 4)
        )
        candidates: list[InventoryCandidateSnapshot] = []
        for unit in result.scalars().all():
            if eligible_dealer_ids is not None and unit.dealer_id not in eligible_dealer_ids:
                continue
            if not inventory_unit_matches_request(unit, vehicle_request):
                continue
            domain = domain_from_url(unit.listing_url)
            candidates.append(
                InventoryCandidateSnapshot(
                    source_type="licensed_api" if (unit.source or "").startswith("marketcheck") else "manual_seed",
                    provider_name="marketcheck_mock" if (unit.source or "").startswith("marketcheck") else unit.source or "cached_inventory",
                    source_url=unit.listing_url,
                    dealer_id=unit.dealer_id,
                    inventory_unit_id=unit.id,
                    year=parse_year(unit.year_range or vehicle_request.year_range),
                    make=unit.make or vehicle_request.make,
                    model=unit.model or vehicle_request.model,
                    trim=unit.trim or vehicle_request.trim,
                    condition="new",
                    vin=unit.vin,
                    stock_number=unit.stock_number,
                    msrp=unit.msrp,
                    advertised_price=unit.advertised_price,
                    availability_status=normalize_availability(unit.availability_status),
                    drivetrain=unit.drivetrain,
                    observed_at=unit.last_seen_at or utc_now(),
                    raw_payload={
                        "inventory_unit_id": unit.id,
                        "source": unit.source,
                        "source_metadata": unit.source_metadata or {},
                    },
                    extraction_confidence=0.9,
                    domain=domain,
                )
            )
        return candidates

    async def _allowlisted_vdp_candidates(
        self,
        db: AsyncSession,
        *,
        vehicle_request: VehicleRequest,
        max_candidates: int,
        eligible_dealer_ids: set[int] | None,
    ) -> list[InventoryCandidateSnapshot]:
        if not truthy_env("INVENTORY_ENABLE_PUBLIC_VDP", False):
            return []
        policy_result = await db.execute(select(DealerDomainPolicy).where(DealerDomainPolicy.active.is_(True)))
        allowed_domains = {
            normalize_domain(policy.domain)
            for policy in policy_result.scalars().all()
            if "public_vdp" in (policy.allowed_ingestion_methods or [])
            and policy.terms_review_status == "approved"
            and policy.robots_status in {"allowed", "not_applicable"}
        }
        if not allowed_domains:
            return []
        unit_result = await db.execute(
            select(InventoryUnit)
            .where(InventoryUnit.listing_url.is_not(None))
            .order_by(InventoryUnit.last_seen_at.desc(), InventoryUnit.id.desc())
            .limit(max_candidates * 4)
        )
        candidates: list[InventoryCandidateSnapshot] = []
        for unit in unit_result.scalars().all():
            if eligible_dealer_ids is not None and unit.dealer_id not in eligible_dealer_ids:
                continue
            domain = domain_from_url(unit.listing_url)
            if domain not in allowed_domains or not inventory_unit_matches_request(unit, vehicle_request):
                continue
            candidates.append(
                InventoryCandidateSnapshot(
                    source_type="dealer_vdp",
                    provider_name="allowlisted_dealer_vdp",
                    source_url=unit.listing_url,
                    dealer_id=unit.dealer_id,
                    inventory_unit_id=unit.id,
                    year=parse_year(unit.year_range or vehicle_request.year_range),
                    make=unit.make or vehicle_request.make,
                    model=unit.model or vehicle_request.model,
                    trim=unit.trim or vehicle_request.trim,
                    condition="new",
                    vin=unit.vin,
                    stock_number=unit.stock_number,
                    msrp=unit.msrp,
                    advertised_price=unit.advertised_price,
                    availability_status=normalize_availability(unit.availability_status),
                    drivetrain=unit.drivetrain,
                    observed_at=unit.last_seen_at or utc_now(),
                    raw_payload={"inventory_unit_id": unit.id, "domain_policy": "allowlisted"},
                    extraction_confidence=0.8,
                    domain=domain,
                )
            )
        return candidates

    async def persist_candidate_snapshot(
        self,
        db: AsyncSession,
        *,
        vehicle_request: VehicleRequest,
        candidate: InventoryCandidateSnapshot,
    ) -> InventorySnapshot:
        source = await self.ensure_source(
            db,
            source_type=candidate.source_type,
            provider_name=candidate.provider_name,
            domain=candidate.domain,
            terms_review_status="approved" if candidate.source_type in {"licensed_api", "manual_seed", "buyer_supplied"} else "unknown",
            robots_status="not_applicable" if candidate.source_type in {"licensed_api", "manual_seed", "buyer_supplied"} else "unknown",
        )
        observed_at = candidate.observed_at or utc_now()
        freshness_hours = hours_since(observed_at)
        vin_validation = self.vpic_client.validate_vin(candidate.vin)
        conflict_flags = list(candidate.conflict_flags or [])
        if candidate.vin and not vin_validation.valid:
            conflict_flags.extend(vin_validation.reasons)
        domain_match = await self._dealer_domain_matches(db, dealer_id=candidate.dealer_id, domain=candidate.domain)
        confidence = score_inventory_confidence(
            vin_valid=vin_validation.valid,
            stock_number=candidate.stock_number,
            dealer_domain_match=domain_match,
            advertised_price=candidate.advertised_price,
            msrp=candidate.msrp,
            freshness_hours=freshness_hours,
            condition=candidate.condition,
            structured_source=candidate.source_type in {"licensed_api", "buyer_supplied", "manual_seed"},
            conflict_flags=conflict_flags,
        )
        snapshot = InventorySnapshot(
            vehicle_request_id=vehicle_request.id,
            dealer_id=candidate.dealer_id,
            inventory_unit_id=candidate.inventory_unit_id,
            source_id=source.id,
            source_url=candidate.source_url,
            observed_at=observed_at,
            freshness_hours=freshness_hours,
            year=candidate.year or parse_year(vehicle_request.year_range),
            make=candidate.make or vehicle_request.make,
            model=candidate.model or vehicle_request.model,
            trim=candidate.trim or vehicle_request.trim,
            condition=candidate.condition,
            vin=vin_validation.vin,
            stock_number=candidate.stock_number,
            msrp=candidate.msrp,
            advertised_price=candidate.advertised_price,
            dealer_discount=candidate.dealer_discount,
            incentives_total=candidate.incentives_total,
            doc_fee=candidate.doc_fee,
            availability_status=candidate.availability_status,
            drivetrain=candidate.drivetrain,
            engine=candidate.engine,
            transmission=candidate.transmission,
            raw_payload_json={
                **(candidate.raw_payload or {}),
                "vpic_validation": vin_validation.model_dump(),
            },
            extraction_confidence=candidate.extraction_confidence,
            inventory_confidence_score=confidence,
            conflict_flags_json=sorted(set(conflict_flags)),
        )
        db.add(snapshot)
        await db.flush()
        return snapshot

    async def _eligible_dealer_ids_for_request(
        self,
        db: AsyncSession,
        *,
        vehicle_request: VehicleRequest,
        radius_miles: int,
    ) -> set[int] | None:
        preferred_state = normalize_us_state_code(getattr(vehicle_request, "purchase_state", None))
        if preferred_state is None and getattr(vehicle_request, "buyer_id", None) is not None:
            buyer = await db.get(Buyer, vehicle_request.buyer_id)
            preferred_state = normalize_us_state_code(buyer.home_state if buyer is not None else None)
        if preferred_state is None:
            return None

        dealer_result = await db.execute(select(Dealer).where(Dealer.active.is_(True)))
        return {
            dealer.id
            for dealer in dealer_result.scalars().all()
            if dealer.id is not None
            and dealer_within_request_search_area(
                vehicle_request,
                preferred_state=preferred_state,
                dealer=dealer,
                radius_miles=radius_miles,
            )
        }

    async def _dealer_domain_matches(self, db: AsyncSession, *, dealer_id: int | None, domain: str | None) -> bool:
        if dealer_id is None or not domain:
            return False
        dealer = await db.get(Dealer, dealer_id)
        if dealer is None:
            return False
        dealer_domain = normalize_domain(dealer.primary_domain)
        return bool(dealer_domain and dealer_domain == normalize_domain(domain))

    async def list_candidates(self, db: AsyncSession, *, vehicle_request_id: int) -> list[dict[str, Any]]:
        result = await db.execute(
            select(InventorySnapshot)
            .where(InventorySnapshot.vehicle_request_id == vehicle_request_id)
            .order_by(
                InventorySnapshot.inventory_confidence_score.desc(),
                InventorySnapshot.freshness_hours.asc(),
                InventorySnapshot.advertised_price.asc().nullslast(),
                InventorySnapshot.id.desc(),
            )
        )
        snapshots = result.scalars().all()
        if not snapshots:
            return []

        source_ids = list({snapshot.source_id for snapshot in snapshots})
        dealer_ids = list({snapshot.dealer_id for snapshot in snapshots if snapshot.dealer_id is not None})
        source_result = await db.execute(select(InventorySource).where(InventorySource.id.in_(source_ids)))
        dealer_result = await db.execute(select(Dealer).where(Dealer.id.in_(dealer_ids))) if dealer_ids else None
        sources = {source.id: source for source in source_result.scalars().all()}
        dealers = {dealer.id: dealer for dealer in dealer_result.scalars().all()} if dealer_result is not None else {}
        comparable_by_snapshot = await latest_market_gap_by_snapshot(db, [snapshot.id for snapshot in snapshots])

        candidates = []
        for snapshot in snapshots:
            source = sources.get(snapshot.source_id)
            dealer = dealers.get(snapshot.dealer_id) if snapshot.dealer_id is not None else None
            market_gap = comparable_by_snapshot.get(snapshot.id)
            allowed_claim_level = allowed_market_claim_level(market_gap)
            can_use = snapshot_can_use_for_outreach(snapshot, source)
            candidates.append(
                {
                    "inventory_snapshot_id": snapshot.id,
                    "dealer": serialize_dealer_for_candidate(dealer) if dealer else None,
                    "vin": snapshot.vin,
                    "stock_number": snapshot.stock_number,
                    "year": snapshot.year,
                    "make": snapshot.make,
                    "model": snapshot.model,
                    "trim": snapshot.trim,
                    "advertised_price": snapshot.advertised_price,
                    "msrp": snapshot.msrp,
                    "availability_status": snapshot.availability_status,
                    "freshness_hours": round(float(snapshot.freshness_hours or 0), 1),
                    "inventory_confidence_score": round(float(snapshot.inventory_confidence_score or 0), 3),
                    "market_gap_summary": serialize_market_gap_summary(market_gap, allowed_claim_level),
                    "source_badge": source_badge(source),
                    "policy_status": "eligible" if can_use else "needs_review",
                    "can_use_for_outreach": can_use,
                }
            )
        return candidates


def score_inventory_confidence(
    *,
    vin_valid: bool,
    stock_number: str | None,
    dealer_domain_match: bool,
    advertised_price: float | None,
    msrp: float | None,
    freshness_hours: float,
    condition: str | None,
    structured_source: bool,
    conflict_flags: Iterable[str],
) -> float:
    score = 0.0
    if vin_valid:
        score += 0.20
    if stock_number:
        score += 0.15
    if dealer_domain_match:
        score += 0.15
    if advertised_price is not None:
        score += 0.10
    if msrp is not None:
        score += 0.10
    if freshness_hours <= inventory_default_freshness_hours():
        score += 0.15
    if (condition or "").strip().lower() == "new":
        score += 0.10
    if structured_source:
        score += 0.15
    if list(conflict_flags):
        score -= 0.25
    return round(min(max(score, 0.0), 1.0), 3)


async def latest_market_gap_by_snapshot(db: AsyncSession, snapshot_ids: list[int]) -> dict[int, Any]:
    if not snapshot_ids:
        return {}
    from packages.db.models import MarketComparableSet

    result = await db.execute(
        select(MarketComparableSet)
        .where(MarketComparableSet.target_inventory_snapshot_id.in_(snapshot_ids))
        .order_by(MarketComparableSet.target_inventory_snapshot_id.asc(), MarketComparableSet.computed_at.desc(), MarketComparableSet.id.desc())
    )
    latest: dict[int, MarketComparableSet] = {}
    for comparable_set in result.scalars().all():
        latest.setdefault(comparable_set.target_inventory_snapshot_id, comparable_set)
    return latest


def allowed_market_claim_level(market_gap: Any | None) -> str:
    if market_gap is None:
        return "none"
    if (
        market_gap.comparable_count >= market_gap_min_comparables()
        and market_gap.dealer_count >= market_gap_min_dealers()
        and market_gap.confidence_score >= 0.80
    ):
        return "market_gap"
    return "none"


def serialize_market_gap_summary(market_gap: Any | None, allowed_claim_level: str) -> dict[str, Any] | None:
    if market_gap is None:
        return None
    return {
        "market_comparable_set_id": market_gap.id,
        "comparable_count": market_gap.comparable_count,
        "dealer_count": market_gap.dealer_count,
        "median_advertised_price": market_gap.median_advertised_price,
        "target_price_gap": market_gap.target_price_gap,
        "confidence_score": round(float(market_gap.confidence_score or 0), 3),
        "allowed_claim_level": allowed_claim_level,
    }


def snapshot_can_use_for_outreach(snapshot: InventorySnapshot, source: InventorySource | None) -> bool:
    if source is None or source.source_type == "search_snippet":
        return False
    if source.terms_review_status in {"blocked", "restricted"}:
        return False
    if (snapshot.condition or "unknown") not in {"new", "unknown"}:
        return False
    return float(snapshot.inventory_confidence_score or 0) >= 0.60


def source_badge(source: InventorySource | None) -> str:
    if source is None:
        return "unknown"
    if source.source_type == "licensed_api":
        return "licensed API"
    if source.source_type == "dealer_vdp":
        return "dealer VDP"
    if source.source_type == "buyer_supplied":
        return "buyer supplied"
    if source.source_type == "manual_seed":
        return "manual seed"
    if source.source_type == "search_snippet":
        return "search snippet"
    return source.provider_name.replace("_", " ")


def serialize_dealer_for_candidate(dealer: Dealer | None) -> dict[str, Any] | None:
    if dealer is None:
        return None
    return {
        "id": dealer.id,
        "rooftop_name": dealer.rooftop_name,
        "group_name": dealer.group_name,
        "city": dealer.city,
        "state": dealer.state,
        "franchise_brand": dealer.franchise_brand,
        "primary_domain": dealer.primary_domain,
        "contact_email": dealer.contact_email,
    }


def median_or_none(values: list[float]) -> float | None:
    clean = [float(value) for value in values if value is not None]
    return float(median(clean)) if clean else None


def parse_year(value: str | int | None) -> int | None:
    if isinstance(value, int):
        return value
    match = re.search(r"\b(20[2-4][0-9])\b", str(value or ""))
    return int(match.group(1)) if match else None


def normalize_availability(value: str | None) -> str:
    normalized = " ".join((value or "").strip().lower().replace("_", " ").split())
    if normalized in {"in stock", "available", "in_stock"}:
        return "available"
    if "transit" in normalized or "incoming" in normalized:
        return "in_transit"
    if "allocated" in normalized:
        return "allocated"
    if "sold order" in normalized:
        return "sold_order"
    return normalized.replace(" ", "_") if normalized else "unknown"


def normalize_domain(value: str | None) -> str | None:
    raw = (value or "").strip().lower()
    if not raw:
        return None
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlparse(raw)
    domain = parsed.netloc or parsed.path
    domain = domain.split("@")[-1].split(":")[0]
    return domain[4:] if domain.startswith("www.") else domain


def domain_from_url(value: str | None) -> str | None:
    return normalize_domain(value)


def hours_since(value: datetime | None) -> float:
    if value is None:
        return 9999.0
    return max((utc_now() - value).total_seconds() / 3600, 0.0)


def effective_sourcing_radius_miles(plan_radius: Any, request_radius: Any) -> int:
    planned = positive_int(plan_radius, 50)
    buyer_allowed = positive_int(request_radius, planned)
    return min(planned, buyer_allowed)


def positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def dealer_within_request_search_area(
    request: VehicleRequest,
    *,
    preferred_state: str | None,
    dealer: Dealer,
    radius_miles: int,
) -> bool:
    if preferred_state is None:
        return True
    dealer_state = normalize_us_state_code(dealer.state)
    if dealer_state is None:
        return False

    preferred_city = normalize_market_city(getattr(request, "search_city", None))
    if preferred_city is None:
        return dealer_state == preferred_state

    city_distance = approximate_city_distance_miles(preferred_state, preferred_city, dealer_state, dealer.city)
    if city_distance is not None:
        return radius_miles > 0 and city_distance <= radius_miles

    if dealer_state == preferred_state:
        return cities_share_local_market(preferred_state, preferred_city, dealer.city)

    state_distance = approximate_state_distance_miles(preferred_state, dealer_state)
    return bool(state_distance is not None and radius_miles > 0 and state_distance <= radius_miles)


def truthy_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(int(raw), minimum)
    except ValueError:
        return default


def inventory_default_freshness_hours() -> int:
    return int_env("INVENTORY_DEFAULT_FRESHNESS_HOURS", 48, 1)


def market_gap_min_comparables() -> int:
    return int_env("MARKET_GAP_MIN_COMPARABLES", 5, 1)


def market_gap_min_dealers() -> int:
    return int_env("MARKET_GAP_MIN_DEALERS", 3, 1)


def market_gap_max_freshness_hours() -> int:
    return int_env("MARKET_GAP_MAX_FRESHNESS_HOURS", 48, 1)


inventory_sourcing_service = InventorySourcingService()
