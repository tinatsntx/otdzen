from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import EntitlementUsage, Purchase, VehicleRequest
from services.billing.catalog import (
    LaunchPackage,
    LaunchPricingCatalog,
    LaunchPricingCatalogError,
    load_launch_package_snapshot,
)


CAPABILITY_VEHICLE_WORKSPACE = "vehicle_workspace"
CAPABILITY_DOCUMENT_SCAN = "document_scan"
CAPABILITY_CLOSING_SHIELD = "closing_shield"
CAPABILITY_AUTOPILOT_REQUEST = "autopilot_request"

ACTIVE_PURCHASE_STATUSES = frozenset({"paid"})
ACTIVE_ENTITLEMENT_STATUSES = frozenset({"available", "active"})


class EntitlementError(ValueError):
    code = "entitlement_error"


class EntitlementDeniedError(EntitlementError):
    code = "entitlement_required"


class EntitlementExhaustedError(EntitlementError):
    code = "entitlement_exhausted"


class EntitlementScopeError(EntitlementError):
    code = "entitlement_scope_mismatch"


class EntitlementIdempotencyError(EntitlementError):
    code = "entitlement_idempotency_conflict"


@dataclass(frozen=True)
class EntitlementResolution:
    purchase: Purchase | None
    package: LaunchPackage | None
    capability: str
    enabled: bool
    limit: int | None
    used: int
    remaining: int | None
    reason: str


async def _usage_total(
    db: AsyncSession,
    *,
    purchase_id: int,
    capability: str,
) -> int:
    result = await db.execute(
        select(func.coalesce(func.sum(EntitlementUsage.units), 0)).where(
            EntitlementUsage.purchase_id == purchase_id,
            EntitlementUsage.capability == capability,
        )
    )
    return int(result.scalar_one() or 0)


def _purchase_package(purchase: Purchase) -> LaunchPackage | None:
    try:
        package = load_launch_package_snapshot(
            purchase.package_snapshot_json,
            expected_package_id=purchase.package_id,
            expected_catalog_version=purchase.package_catalog_version,
        )
    except LaunchPricingCatalogError:
        return None
    if (
        purchase.scope_type != package.entitlements.scope_type
        or purchase.amount_cents != package.price_cents
        or str(purchase.currency or "").strip().lower() != package.currency
    ):
        return None
    return package


async def resolve_entitlement(
    db: AsyncSession,
    *,
    buyer_id: int,
    capability: str,
    vehicle_request_id: int | None = None,
    purchase_id: int | None = None,
    catalog: LaunchPricingCatalog | None = None,
) -> EntitlementResolution:
    query = select(Purchase).where(
        Purchase.buyer_id == buyer_id,
        Purchase.status.in_(ACTIVE_PURCHASE_STATUSES),
        Purchase.entitlement_status.in_(ACTIVE_ENTITLEMENT_STATUSES),
    )
    if purchase_id is not None:
        query = query.where(Purchase.id == purchase_id)
    if vehicle_request_id is not None:
        query = query.where(
            (Purchase.vehicle_request_id == vehicle_request_id)
            | (Purchase.vehicle_request_id.is_(None))
        )
    query = query.order_by(
        Purchase.vehicle_request_id.is_(None).asc(),
        Purchase.paid_at.asc(),
        Purchase.id.asc(),
    )
    purchases = (await db.execute(query)).scalars().all()

    exhausted: EntitlementResolution | None = None
    for purchase in purchases:
        from services.pilot.benefits import grant_is_paid
        if not await grant_is_paid(db, purchase):
            continue
        package = _purchase_package(purchase)
        if package is None or not package.entitlements.capability_enabled(capability):
            continue
        limit = package.entitlements.capability_limit(capability)
        used = await _usage_total(
            db,
            purchase_id=purchase.id,
            capability=capability,
        )
        remaining = None if limit is None else max(limit - used, 0)
        resolution = EntitlementResolution(
            purchase=purchase,
            package=package,
            capability=capability,
            enabled=limit is None or used < limit,
            limit=limit,
            used=used,
            remaining=remaining,
            reason="available" if limit is None or used < limit else "exhausted",
        )
        if resolution.enabled:
            return resolution
        exhausted = exhausted or resolution

    if exhausted is not None:
        return exhausted
    return EntitlementResolution(
        purchase=None,
        package=None,
        capability=capability,
        enabled=False,
        limit=0,
        used=0,
        remaining=0,
        reason="purchase_required",
    )


async def _lock_purchase(
    db: AsyncSession,
    *,
    purchase_id: int,
) -> Purchase | None:
    result = await db.execute(
        select(Purchase)
        .where(Purchase.id == purchase_id)
        .with_for_update()
    )
    return result.scalar_one_or_none()


async def _validate_vehicle_request_scope(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int,
) -> VehicleRequest:
    vehicle_request = await db.get(VehicleRequest, vehicle_request_id)
    if vehicle_request is None or vehicle_request.buyer_id != buyer_id:
        raise EntitlementScopeError("Vehicle request is outside the buyer scope")
    return vehicle_request


async def bind_purchase_to_vehicle_request(
    db: AsyncSession,
    *,
    purchase_id: int,
    buyer_id: int,
    vehicle_request_id: int,
) -> Purchase:
    await _validate_vehicle_request_scope(
        db,
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
    )
    purchase = await _lock_purchase(db, purchase_id=purchase_id)
    if (
        purchase is None
        or purchase.buyer_id != buyer_id
        or purchase.status not in ACTIVE_PURCHASE_STATUSES
        or purchase.entitlement_status not in ACTIVE_ENTITLEMENT_STATUSES
    ):
        raise EntitlementDeniedError("An active paid purchase is required")
    if purchase.scope_type != "vehicle_request":
        raise EntitlementScopeError(
            "Purchase is not scoped to a vehicle request"
        )
    if (
        purchase.vehicle_request_id is not None
        and purchase.vehicle_request_id != vehicle_request_id
    ):
        raise EntitlementScopeError(
            "Purchase is already bound to another vehicle request"
        )
    if purchase.vehicle_request_id is None:
        purchase.vehicle_request_id = vehicle_request_id
        purchase.entitlement_status = "active"
        purchase.updated_at = utc_now()
        await db.flush()
    return purchase


async def _find_existing_usage(
    db: AsyncSession,
    *,
    buyer_id: int,
    idempotency_key: str,
    purchase_id: int | None,
) -> EntitlementUsage | None:
    query = (
        select(EntitlementUsage)
        .join(Purchase, Purchase.id == EntitlementUsage.purchase_id)
        .where(
            Purchase.buyer_id == buyer_id,
            EntitlementUsage.buyer_id == buyer_id,
            EntitlementUsage.idempotency_key == idempotency_key,
        )
    )
    if purchase_id is not None:
        query = query.where(EntitlementUsage.purchase_id == purchase_id)
    usages = (
        await db.execute(
            query.order_by(EntitlementUsage.id.asc()).limit(2)
        )
    ).scalars().all()
    if len(usages) > 1:
        raise EntitlementIdempotencyError(
            "Idempotency key is ambiguous across entitlement purchases"
        )
    return usages[0] if usages else None


def _validated_existing_usage(
    existing: EntitlementUsage,
    *,
    capability: str,
    units: int,
    vehicle_request_id: int | None,
    resource_type: str | None,
    resource_id: str | None,
) -> EntitlementUsage:
    if (
        existing.capability != capability
        or existing.units != units
        or existing.vehicle_request_id != vehicle_request_id
        or existing.resource_type != resource_type
        or existing.resource_id != resource_id
    ):
        raise EntitlementIdempotencyError(
            "Idempotency key was already used for different entitlement usage"
        )
    return existing


async def consume_entitlement(
    db: AsyncSession,
    *,
    buyer_id: int,
    capability: str,
    idempotency_key: str,
    units: int = 1,
    vehicle_request_id: int | None = None,
    purchase_id: int | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    catalog: LaunchPricingCatalog | None = None,
) -> EntitlementUsage:
    if units <= 0:
        raise ValueError("Entitlement usage units must be positive")
    normalized_key = str(idempotency_key or "").strip()
    if not normalized_key:
        raise ValueError("Entitlement usage idempotency key is required")

    if vehicle_request_id is not None:
        await _validate_vehicle_request_scope(
            db,
            buyer_id=buyer_id,
            vehicle_request_id=vehicle_request_id,
        )

    existing = await _find_existing_usage(
        db,
        buyer_id=buyer_id,
        idempotency_key=normalized_key,
        purchase_id=purchase_id,
    )
    if existing is not None:
        return _validated_existing_usage(
            existing,
            capability=capability,
            units=units,
            vehicle_request_id=vehicle_request_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )

    if purchase_id is not None and vehicle_request_id is not None:
        requested_purchase = await db.get(Purchase, purchase_id)
        if (
            requested_purchase is not None
            and requested_purchase.buyer_id == buyer_id
            and requested_purchase.vehicle_request_id is not None
            and requested_purchase.vehicle_request_id != vehicle_request_id
        ):
            raise EntitlementScopeError(
                "Purchase is already bound to another vehicle request"
            )

    resolution = await resolve_entitlement(
        db,
        buyer_id=buyer_id,
        capability=capability,
        vehicle_request_id=vehicle_request_id,
        purchase_id=purchase_id,
        catalog=catalog,
    )
    if resolution.purchase is None:
        raise EntitlementDeniedError("A qualifying paid purchase is required")
    if not resolution.enabled:
        raise EntitlementExhaustedError(
            f"{capability} entitlement has been exhausted"
        )

    purchase = await _lock_purchase(db, purchase_id=resolution.purchase.id)
    from services.pilot.benefits import grant_is_paid
    if purchase is not None and not await grant_is_paid(db, purchase):
        raise EntitlementDeniedError("The linked Autopilot payment is no longer paid")
    if (
        purchase is None
        or purchase.buyer_id != buyer_id
        or purchase.status not in ACTIVE_PURCHASE_STATUSES
        or purchase.entitlement_status not in ACTIVE_ENTITLEMENT_STATUSES
    ):
        raise EntitlementDeniedError("A qualifying paid purchase is required")

    existing = await _find_existing_usage(
        db,
        buyer_id=buyer_id,
        idempotency_key=normalized_key,
        purchase_id=purchase.id,
    )
    if existing is not None:
        return _validated_existing_usage(
            existing,
            capability=capability,
            units=units,
            vehicle_request_id=vehicle_request_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )

    if vehicle_request_id is not None:
        purchase = await bind_purchase_to_vehicle_request(
            db,
            purchase_id=purchase.id,
            buyer_id=buyer_id,
            vehicle_request_id=vehicle_request_id,
        )

    package = _purchase_package(purchase)
    if package is None or not package.entitlements.capability_enabled(capability):
        raise EntitlementDeniedError(
            f"Purchase does not include capability: {capability}"
        )
    limit = package.entitlements.capability_limit(capability)
    used = await _usage_total(
        db,
        purchase_id=purchase.id,
        capability=capability,
    )
    if limit is not None and used + units > limit:
        raise EntitlementExhaustedError(
            f"{capability} entitlement has been exhausted"
        )

    try:
        async with db.begin_nested():
            usage = EntitlementUsage(
                purchase_id=purchase.id,
                buyer_id=buyer_id,
                vehicle_request_id=vehicle_request_id,
                capability=capability,
                units=units,
                resource_type=resource_type,
                resource_id=resource_id,
                idempotency_key=normalized_key,
                metadata_json=dict(metadata or {}),
            )
            db.add(usage)
            await db.flush()
    except IntegrityError:
        existing = await _find_existing_usage(
            db,
            buyer_id=buyer_id,
            idempotency_key=normalized_key,
            purchase_id=purchase.id,
        )
        if existing is None:
            raise
        return _validated_existing_usage(
            existing,
            capability=capability,
            units=units,
            vehicle_request_id=vehicle_request_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    return usage
