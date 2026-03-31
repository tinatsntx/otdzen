from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import httpx

from services.pricing.modules.types import OfficialSourceRefData, VehicleIdentityResolution


VPIC_URL = "https://vpic.nhtsa.dot.gov/api/vehicles"
FUEL_ECONOMY_MENU_URL = "https://www.fueleconomy.gov/ws/rest/vehicle/menu/options"
LAST_VERIFIED_AT = datetime(2026, 3, 31)
VIN_PATTERN = re.compile(r"\b([A-HJ-NPR-Z0-9]{17})\b", re.IGNORECASE)
STOCK_PATTERN = re.compile(r"(?:stock|stk|inventory)[^A-Z0-9]?([A-Z0-9-]{4,})", re.IGNORECASE)


def _collapse_whitespace(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.strip().split())
    return cleaned or None


def _normalize_vin(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", value).upper()
    return cleaned if len(cleaned) == 17 else None


def _extract_vin_from_text(value: str | None) -> str | None:
    if not value:
        return None
    match = VIN_PATTERN.search(value.upper())
    return match.group(1) if match else None


def _extract_stock_from_text(value: str | None) -> str | None:
    if not value:
        return None
    match = STOCK_PATTERN.search(value)
    if not match:
        return None
    stock = re.sub(r"[^A-Za-z0-9-]", "", match.group(1)).upper()
    return stock or None


def _extract_vehicle_hints_from_url(listing_url: str | None) -> tuple[str | None, str | None]:
    if not listing_url:
        return None, None
    parsed = urlparse(listing_url)
    query_values = parse_qs(parsed.query)
    candidates = [parsed.path, parsed.query, parsed.fragment]
    for values in query_values.values():
        candidates.extend(values)
    joined = " ".join(value for value in candidates if value)
    return _extract_vin_from_text(joined), _extract_stock_from_text(joined)


def _normalize_make_or_model(value: str | None) -> str | None:
    collapsed = _collapse_whitespace(value)
    return collapsed.title() if collapsed else None


def _best_option_match(trim_label: str | None, options: list[tuple[str, str]]) -> tuple[str | None, str | None]:
    if not options:
        return None, None
    if not trim_label:
        return options[0]

    normalized_target = trim_label.casefold()
    tokens = set(re.findall(r"[a-z0-9]+", normalized_target))
    best: tuple[int, tuple[str, str] | None] = (-1, None)
    for vehicle_id, label in options:
        normalized_label = label.casefold()
        score = 0
        if normalized_label == normalized_target:
            score += 100
        if normalized_target in normalized_label or normalized_label in normalized_target:
            score += 20
        score += len(tokens.intersection(re.findall(r"[a-z0-9]+", normalized_label)))
        if score > best[0]:
            best = (score, (vehicle_id, label))
    return best[1] if best[1] else (None, None)


@dataclass(slots=True)
class CachedResponse:
    payload: dict[str, Any]


class IdentityResolver:
    def __init__(self) -> None:
        self._cache: dict[str, CachedResponse] = {}
        self._cache_lock = asyncio.Lock()

    async def resolve(
        self,
        *,
        vin: str | None,
        stock_number: str | None,
        year: int | None,
        make: str | None,
        model: str | None,
        trim_label: str | None,
        drivetrain: str | None = None,
        listing_url: str | None = None,
    ) -> VehicleIdentityResolution:
        normalized_vin = _normalize_vin(vin)
        normalized_stock = _collapse_whitespace(stock_number)
        hinted_vin, hinted_stock = _extract_vehicle_hints_from_url(listing_url)
        normalized_vin = normalized_vin or hinted_vin
        normalized_stock = normalized_stock or hinted_stock

        vpic_payload: dict[str, Any] = {}
        if normalized_vin:
            vpic_payload = await self._fetch_vpic(normalized_vin, model_year=year)

        decoded = self._normalize_vpic_payload(vpic_payload)
        resolved_year = decoded.get("year") or year
        resolved_make = decoded.get("make") or _normalize_make_or_model(make)
        resolved_model = decoded.get("model") or _collapse_whitespace(model)
        resolved_trim = decoded.get("trim_label") or _collapse_whitespace(trim_label)
        fuel_type = decoded.get("fuel_type")
        body_class = decoded.get("body_class")
        resolved_drivetrain = decoded.get("drivetrain") or _collapse_whitespace(drivetrain)
        manufacturer_name = decoded.get("manufacturer_name")

        fueleconomy_vehicle_id = None
        if resolved_year and resolved_make and resolved_model:
            options = await self._fetch_fuel_economy_options(
                year=resolved_year,
                make=resolved_make,
                model=resolved_model,
            )
            matched_vehicle_id, matched_label = _best_option_match(resolved_trim, options)
            fueleconomy_vehicle_id = matched_vehicle_id
            resolved_trim = resolved_trim or matched_label

        unresolved_fields = tuple(
            field_name
            for field_name, value in (
                ("vin", normalized_vin),
                ("year", resolved_year),
                ("make", resolved_make),
                ("model", resolved_model),
                ("trim_label", resolved_trim),
            )
            if value in {None, ""}
        )
        confidence = "low"
        if normalized_vin and decoded:
            confidence = "high"
        elif resolved_year and resolved_make and resolved_model:
            confidence = "medium"

        source_refs: list[OfficialSourceRefData] = []
        if normalized_vin:
            source_refs.append(
                OfficialSourceRefData(
                    source_category="vehicle_identity",
                    authority_name="NHTSA vPIC",
                    source_url="https://vpic.nhtsa.dot.gov/api/",
                    source_title="NHTSA Vehicle Product Information Catalog API",
                    jurisdiction="US",
                    effective_from="2026-03-31",
                    last_verified_at=LAST_VERIFIED_AT,
                    notes="VIN decode used as the primary identity source.",
                )
            )
        if resolved_year and resolved_make and resolved_model:
            source_refs.append(
                OfficialSourceRefData(
                    source_category="vehicle_options",
                    authority_name="FuelEconomy.gov",
                    source_url="https://www.fueleconomy.gov/feg/ws/",
                    source_title="FuelEconomy.gov vehicle menu web services",
                    jurisdiction="US",
                    effective_from="2026-03-31",
                    last_verified_at=LAST_VERIFIED_AT,
                    notes="Trim/options reconciliation used to improve provisional matching.",
                )
            )

        return VehicleIdentityResolution(
            vin=normalized_vin,
            stock_number=normalized_stock,
            year=resolved_year,
            make=resolved_make,
            model=resolved_model,
            trim_label=resolved_trim,
            body_class=body_class,
            drivetrain=resolved_drivetrain,
            fuel_type=fuel_type,
            manufacturer_name=manufacturer_name,
            vpic_decoded=bool(decoded),
            vpic_payload=vpic_payload,
            fueleconomy_vehicle_id=fueleconomy_vehicle_id,
            confidence=confidence,
            unresolved_fields=unresolved_fields,
            source_refs=tuple(source_refs),
        )

    async def _fetch_vpic(self, vin: str, *, model_year: int | None) -> dict[str, Any]:
        cache_key = f"vpic:{vin}:{model_year or 0}"
        async with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached.payload

        url = f"{VPIC_URL}/DecodeVinValuesExtended/{vin}"
        params = {"format": "json"}
        if model_year:
            params["modelyear"] = str(model_year)

        payload: dict[str, Any] = {}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                raw_payload = response.json()
                if isinstance(raw_payload, dict):
                    payload = raw_payload
        except (httpx.HTTPError, ValueError):
            payload = {}

        async with self._cache_lock:
            self._cache[cache_key] = CachedResponse(payload=payload)
        return payload

    async def _fetch_fuel_economy_options(self, *, year: int, make: str, model: str) -> list[tuple[str, str]]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    FUEL_ECONOMY_MENU_URL,
                    params={"year": str(year), "make": make, "model": model},
                )
                response.raise_for_status()
            root = ElementTree.fromstring(response.text)
        except (httpx.HTTPError, ElementTree.ParseError, ValueError):
            return []

        options: list[tuple[str, str]] = []
        for node in root.findall("./menuItem"):
            text_node = node.find("./text")
            value_node = node.find("./value")
            label = _collapse_whitespace(text_node.text if text_node is not None else None)
            vehicle_id = _collapse_whitespace(value_node.text if value_node is not None else None)
            if label and vehicle_id:
                options.append((vehicle_id, label))
        return options

    def _normalize_vpic_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        results = payload.get("Results")
        if not isinstance(results, list) or not results:
            return {}
        row = results[0] if isinstance(results[0], dict) else {}
        if not isinstance(row, dict):
            return {}

        year = None
        raw_year = row.get("ModelYear") or row.get("Model Year")
        if raw_year:
            try:
                year = int(str(raw_year).strip())
            except ValueError:
                year = None

        return {
            "year": year,
            "make": _normalize_make_or_model(row.get("Make")),
            "model": _collapse_whitespace(row.get("Model")),
            "trim_label": _collapse_whitespace(row.get("Trim")),
            "body_class": _collapse_whitespace(row.get("BodyClass")),
            "drivetrain": _collapse_whitespace(row.get("DriveType")),
            "fuel_type": _collapse_whitespace(row.get("FuelTypePrimary")),
            "manufacturer_name": _collapse_whitespace(row.get("Manufacturer")),
        }


identity_resolver = IdentityResolver()

