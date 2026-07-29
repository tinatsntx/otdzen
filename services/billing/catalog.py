from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


LAUNCH_PRICING_PATH = (
    Path(__file__).resolve().parents[2] / "packages" / "core" / "launch_pricing.json"
)


class LaunchPricingCatalogError(ValueError):
    pass


_MISSING = object()


@dataclass(frozen=True)
class PackageEntitlements:
    scope_type: str
    vehicle_workspace_limit: int
    # None is an explicit unlimited allowance within this package's scope.
    document_scan_limit: int | None
    closing_shield_enabled: bool
    autopilot_request_limit: int

    def capability_enabled(self, capability: str) -> bool:
        if capability == "vehicle_workspace":
            return self.vehicle_workspace_limit > 0
        if capability == "document_scan":
            return self.document_scan_limit is None or self.document_scan_limit > 0
        if capability == "closing_shield":
            return self.closing_shield_enabled
        if capability == "autopilot_request":
            return self.autopilot_request_limit > 0
        return False

    def capability_limit(self, capability: str) -> int | None:
        if capability == "vehicle_workspace":
            return self.vehicle_workspace_limit
        if capability == "document_scan":
            return self.document_scan_limit
        if capability == "closing_shield":
            return None if self.closing_shield_enabled else 0
        if capability == "autopilot_request":
            return self.autopilot_request_limit
        return 0


@dataclass(frozen=True)
class LaunchPackage:
    package_id: str
    name: str
    price_cents: int
    availability: str
    entitlements: PackageEntitlements
    catalog_version: str
    currency: str = "usd"
    is_add_on: bool = False

    @property
    def checkout_eligible(self) -> bool:
        return self.availability == "available" and self.price_cents > 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "package_id": self.package_id,
            "name": self.name,
            "price_cents": self.price_cents,
            "currency": self.currency,
            "availability": self.availability,
            "catalog_version": self.catalog_version,
            "is_add_on": self.is_add_on,
            "entitlements": {
                "scope_type": self.entitlements.scope_type,
                "vehicle_workspace_limit": (
                    self.entitlements.vehicle_workspace_limit
                ),
                "document_scan_limit": self.entitlements.document_scan_limit,
                "closing_shield_enabled": (
                    self.entitlements.closing_shield_enabled
                ),
                "autopilot_request_limit": (
                    self.entitlements.autopilot_request_limit
                ),
            },
        }


@dataclass(frozen=True)
class LaunchPricingCatalog:
    version: str
    model: str
    billing_provider: str
    packages: dict[str, LaunchPackage]

    def get_package(self, package_id: str) -> LaunchPackage:
        normalized = str(package_id or "").strip()
        package = self.packages.get(normalized)
        if package is None:
            raise LaunchPricingCatalogError(f"Unknown launch package: {normalized}")
        return package

    def get_checkout_package(self, package_id: str) -> LaunchPackage:
        package = self.get_package(package_id)
        if not package.checkout_eligible:
            raise LaunchPricingCatalogError(
                f"Launch package is not checkout eligible: {package.package_id}"
            )
        return package


def _required_string(payload: dict[str, Any], key: str, *, context: str) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise LaunchPricingCatalogError(f"{context}.{key} must be a non-empty string")
    return value


def _non_negative_int(
    payload: dict[str, Any],
    key: str,
    *,
    context: str,
    allow_none: bool = False,
) -> int | None:
    value = payload.get(key, _MISSING)
    if value is _MISSING:
        expectation = (
            "a non-negative integer or explicit null"
            if allow_none
            else "a non-negative integer"
        )
        raise LaunchPricingCatalogError(f"{context}.{key} must be {expectation}")
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        expectation = "a non-negative integer or null" if allow_none else "a non-negative integer"
        raise LaunchPricingCatalogError(f"{context}.{key} must be {expectation}")
    return value


def _parse_entitlements(
    payload: dict[str, Any],
    *,
    context: str,
) -> PackageEntitlements:
    raw = payload.get("entitlements")
    if not isinstance(raw, dict):
        raise LaunchPricingCatalogError(f"{context}.entitlements must be an object")
    closing_shield_enabled = raw.get("closing_shield_enabled")
    if not isinstance(closing_shield_enabled, bool):
        raise LaunchPricingCatalogError(
            f"{context}.entitlements.closing_shield_enabled must be a boolean"
        )
    return PackageEntitlements(
        scope_type=_required_string(
            raw,
            "scope_type",
            context=f"{context}.entitlements",
        ),
        vehicle_workspace_limit=int(
            _non_negative_int(
                raw,
                "vehicle_workspace_limit",
                context=f"{context}.entitlements",
            )
        ),
        document_scan_limit=_non_negative_int(
            raw,
            "document_scan_limit",
            context=f"{context}.entitlements",
            allow_none=True,
        ),
        closing_shield_enabled=closing_shield_enabled,
        autopilot_request_limit=int(
            _non_negative_int(
                raw,
                "autopilot_request_limit",
                context=f"{context}.entitlements",
            )
        ),
    )


def _parse_package(
    payload: dict[str, Any],
    *,
    catalog_version: str,
    context: str,
    is_add_on: bool,
) -> LaunchPackage:
    package_id = _required_string(payload, "id", context=context)
    price_cents = _non_negative_int(payload, "price_cents", context=context)
    return LaunchPackage(
        package_id=package_id,
        name=_required_string(payload, "name", context=context),
        price_cents=int(price_cents),
        availability=_required_string(payload, "availability", context=context),
        entitlements=_parse_entitlements(payload, context=context),
        catalog_version=catalog_version,
        is_add_on=is_add_on,
    )


def load_launch_package_snapshot(
    payload: Any,
    *,
    expected_package_id: str | None = None,
    expected_catalog_version: str | None = None,
) -> LaunchPackage:
    context = "purchase.package_snapshot_json"
    if not isinstance(payload, dict):
        raise LaunchPricingCatalogError(f"{context} must be an object")

    package_id = _required_string(payload, "package_id", context=context)
    catalog_version = _required_string(payload, "catalog_version", context=context)
    currency = _required_string(payload, "currency", context=context).lower()
    is_add_on = payload.get("is_add_on", _MISSING)
    if not isinstance(is_add_on, bool):
        raise LaunchPricingCatalogError(f"{context}.is_add_on must be a boolean")

    normalized_expected_package_id = str(expected_package_id or "").strip()
    if (
        normalized_expected_package_id
        and package_id != normalized_expected_package_id
    ):
        raise LaunchPricingCatalogError(
            f"{context}.package_id does not match the purchase"
        )
    normalized_expected_catalog_version = str(
        expected_catalog_version or ""
    ).strip()
    if (
        normalized_expected_catalog_version
        and catalog_version != normalized_expected_catalog_version
    ):
        raise LaunchPricingCatalogError(
            f"{context}.catalog_version does not match the purchase"
        )

    price_cents = _non_negative_int(
        payload,
        "price_cents",
        context=context,
    )
    return LaunchPackage(
        package_id=package_id,
        name=_required_string(payload, "name", context=context),
        price_cents=int(price_cents),
        availability=_required_string(payload, "availability", context=context),
        entitlements=_parse_entitlements(payload, context=context),
        catalog_version=catalog_version,
        currency=currency,
        is_add_on=is_add_on,
    )


def load_launch_pricing_catalog(
    path: str | Path | None = None,
) -> LaunchPricingCatalog:
    catalog_path = Path(path) if path is not None else LAUNCH_PRICING_PATH
    try:
        payload = json.loads(catalog_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise LaunchPricingCatalogError(
            f"Unable to read launch pricing catalog: {catalog_path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise LaunchPricingCatalogError(
            f"Launch pricing catalog is not valid JSON: {catalog_path}"
        ) from exc
    if not isinstance(payload, dict):
        raise LaunchPricingCatalogError("Launch pricing catalog must be an object")

    version = _required_string(payload, "version", context="catalog")
    model = _required_string(payload, "model", context="catalog")
    billing_provider = _required_string(
        payload,
        "planned_billing_provider",
        context="catalog",
    )
    if model != "one_time_per_vehicle":
        raise LaunchPricingCatalogError(
            "Launch pricing catalog must use one_time_per_vehicle"
        )
    if billing_provider != "stripe":
        raise LaunchPricingCatalogError(
            "Launch pricing catalog billing provider must be stripe"
        )

    packages: dict[str, LaunchPackage] = {}
    groups = (
        ("packages", False),
        ("optional_add_ons", True),
    )
    for group_name, is_add_on in groups:
        raw_group = payload.get(group_name)
        if not isinstance(raw_group, list):
            raise LaunchPricingCatalogError(f"catalog.{group_name} must be a list")
        for index, raw_package in enumerate(raw_group):
            context = f"catalog.{group_name}[{index}]"
            if not isinstance(raw_package, dict):
                raise LaunchPricingCatalogError(f"{context} must be an object")
            package = _parse_package(
                raw_package,
                catalog_version=version,
                context=context,
                is_add_on=is_add_on,
            )
            if package.package_id in packages:
                raise LaunchPricingCatalogError(
                    f"Duplicate launch package id: {package.package_id}"
                )
            packages[package.package_id] = package

    return LaunchPricingCatalog(
        version=version,
        model=model,
        billing_provider=billing_provider,
        packages=packages,
    )
