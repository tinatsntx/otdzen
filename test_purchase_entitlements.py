import asyncio
from dataclasses import replace
import json

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import FinanceMode
from packages.db.database import Base
from packages.db.models import (
    Buyer,
    EntitlementUsage,
    Purchase,
    PurchaseProviderEvent,
    VehicleRequest,
)
from services.billing.catalog import (
    LAUNCH_PRICING_PATH,
    LaunchPricingCatalogError,
    load_launch_pricing_catalog,
)
from services.billing.entitlements import (
    CAPABILITY_AUTOPILOT_REQUEST,
    CAPABILITY_CLOSING_SHIELD,
    CAPABILITY_DOCUMENT_SCAN,
    CAPABILITY_VEHICLE_WORKSPACE,
    EntitlementDeniedError,
    EntitlementExhaustedError,
    EntitlementIdempotencyError,
    EntitlementScopeError,
    consume_entitlement,
    resolve_entitlement,
)
import services.billing.entitlements as entitlement_service


async def _run_scenario(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        await scenario(session_factory)
    finally:
        await engine.dispose()


async def _seed_buyer_request_and_purchase(
    session_factory,
    *,
    package_id: str = "deal_check_pass",
    buyer_email: str = "buyer@example.com",
):
    catalog = load_launch_pricing_catalog()
    package = catalog.get_package(package_id)
    async with session_factory() as session:
        buyer = Buyer(
            email=buyer_email,
            home_state="TX",
            subscription_tier="free",
        )
        session.add(buyer)
        await session.flush()
        vehicle_request = VehicleRequest(
            buyer_id=buyer.id,
            purchase_state="TX",
            search_city="Austin",
            registration_state="TX",
            make="Toyota",
            model="Camry",
            trim="LE",
            year_range="2026",
            msrp_cap=35000,
            target_otd=33000,
            finance_mode=FinanceMode.CASH,
            radius_miles=50,
        )
        session.add(vehicle_request)
        await session.flush()
        purchase = Purchase(
            buyer_id=buyer.id,
            package_id=package.package_id,
            package_catalog_version=catalog.version,
            package_snapshot_json=package.snapshot(),
            scope_type=package.entitlements.scope_type,
            provider="stripe",
            expected_provider_price_id=f"price_mock_{package.package_id}",
            expected_livemode=False,
            status="paid",
            entitlement_status="available",
            mode="mock",
            amount_cents=package.price_cents,
            currency=package.currency,
            idempotency_key=f"purchase:{buyer.id}:{package.package_id}",
        )
        session.add(purchase)
        await session.commit()
        return buyer.id, vehicle_request.id, purchase.id


def test_canonical_launch_catalog_exposes_machine_readable_caps():
    catalog = load_launch_pricing_catalog()

    deal_check = catalog.get_checkout_package("deal_check_pass")
    assert deal_check.entitlements.vehicle_workspace_limit == 1
    assert deal_check.entitlements.document_scan_limit == 5
    assert deal_check.entitlements.closing_shield_enabled is True
    assert deal_check.entitlements.autopilot_request_limit == 0

    closing = catalog.get_checkout_package("closing_shield_only")
    assert closing.entitlements.scope_type == "vehicle_request"
    assert closing.entitlements.vehicle_workspace_limit == 0
    assert closing.entitlements.document_scan_limit is None
    assert closing.entitlements.capability_enabled("document_scan") is True
    assert closing.entitlements.capability_limit("document_scan") is None
    assert closing.entitlements.closing_shield_enabled is True

    autopilot = catalog.get_package("autopilot_buy")
    assert autopilot.entitlements.vehicle_workspace_limit == 1
    assert autopilot.entitlements.document_scan_limit is None
    assert autopilot.entitlements.capability_enabled("document_scan") is True
    assert autopilot.entitlements.autopilot_request_limit == 1
    # The $99 package is purchasable through the dedicated activation
    # checkout; generic package checkout must keep excluding it.
    from services.billing.checkout import BLOCKED_GENERIC_CHECKOUT_PACKAGE_IDS
    assert "autopilot_buy" in BLOCKED_GENERIC_CHECKOUT_PACKAGE_IDS

    with pytest.raises(LaunchPricingCatalogError):
        catalog.get_checkout_package("free_quote_audit")
    with pytest.raises(LaunchPricingCatalogError):
        catalog.get_checkout_package("complex_deal_add_on")


def test_catalog_loader_fails_closed_when_capabilities_are_missing(tmp_path):
    payload = json.loads(LAUNCH_PRICING_PATH.read_text(encoding="utf-8"))
    payload["packages"][1].pop("entitlements")
    invalid_path = tmp_path / "launch_pricing.json"
    invalid_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(
        LaunchPricingCatalogError,
        match="entitlements must be an object",
    ):
        load_launch_pricing_catalog(invalid_path)


def test_catalog_loader_distinguishes_missing_cap_from_explicit_unlimited(tmp_path):
    payload = json.loads(LAUNCH_PRICING_PATH.read_text(encoding="utf-8"))
    closing_shield = next(
        package
        for package in payload["packages"]
        if package["id"] == "closing_shield_only"
    )
    assert closing_shield["entitlements"]["document_scan_limit"] is None

    explicit_null_path = tmp_path / "explicit-null.json"
    explicit_null_path.write_text(json.dumps(payload), encoding="utf-8")
    explicit_null = load_launch_pricing_catalog(explicit_null_path)
    assert (
        explicit_null.get_package(
            "closing_shield_only"
        ).entitlements.document_scan_limit
        is None
    )

    closing_shield["entitlements"].pop("document_scan_limit")
    missing_path = tmp_path / "missing-cap.json"
    missing_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(
        LaunchPricingCatalogError,
        match="document_scan_limit must be",
    ):
        load_launch_pricing_catalog(missing_path)


def test_purchase_provider_event_ids_are_database_unique():
    async def scenario(session_factory):
        buyer_id, _request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        assert buyer_id > 0
        async with session_factory() as session:
            session.add(
                PurchaseProviderEvent(
                    purchase_id=purchase_id,
                    provider="stripe",
                    event_id="evt_unique",
                    event_type="checkout.session.completed",
                    status="processed",
                    payload_summary_json={},
                )
            )
            await session.commit()

        async with session_factory() as session:
            session.add(
                PurchaseProviderEvent(
                    purchase_id=purchase_id,
                    provider="stripe",
                    event_id="evt_unique",
                    event_type="checkout.session.completed",
                    status="processed",
                    payload_summary_json={},
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()

    asyncio.run(_run_scenario(scenario))


def test_paid_entitlements_use_purchase_snapshot_across_catalog_drift():
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        catalog = load_launch_pricing_catalog()
        current_package = catalog.get_package("deal_check_pass")
        drifted_package = replace(
            current_package,
            entitlements=replace(
                current_package.entitlements,
                document_scan_limit=1,
            ),
        )
        drifted_catalog = replace(
            catalog,
            version="future-catalog-version",
            packages={
                **catalog.packages,
                "deal_check_pass": drifted_package,
            },
        )

        async with session_factory() as session:
            resolution = await resolve_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_DOCUMENT_SCAN,
                catalog=drifted_catalog,
            )

        assert resolution.enabled is True
        assert resolution.limit == 5
        assert resolution.package is not None
        assert resolution.package.catalog_version == catalog.version
        assert resolution.package.entitlements.document_scan_limit == 5

    asyncio.run(_run_scenario(scenario))


def test_malformed_purchase_snapshot_fails_closed():
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        async with session_factory() as session:
            purchase = await session.get(Purchase, purchase_id)
            malformed_snapshot = json.loads(
                json.dumps(purchase.package_snapshot_json)
            )
            malformed_snapshot["entitlements"].pop("document_scan_limit")
            purchase.package_snapshot_json = malformed_snapshot
            await session.commit()

        async with session_factory() as session:
            resolution = await resolve_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_DOCUMENT_SCAN,
            )
            assert resolution.enabled is False
            assert resolution.reason == "purchase_required"

            with pytest.raises(EntitlementDeniedError):
                await consume_entitlement(
                    session,
                    buyer_id=buyer_id,
                    purchase_id=purchase_id,
                    vehicle_request_id=request_id,
                    capability=CAPABILITY_DOCUMENT_SCAN,
                    idempotency_key="malformed-snapshot-scan",
                )

    asyncio.run(_run_scenario(scenario))


def test_purchase_snapshot_version_mismatch_fails_closed():
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        async with session_factory() as session:
            purchase = await session.get(Purchase, purchase_id)
            purchase.package_catalog_version = "tampered-catalog-version"
            await session.commit()

        async with session_factory() as session:
            resolution = await resolve_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_DOCUMENT_SCAN,
            )

        assert resolution.enabled is False
        assert resolution.reason == "purchase_required"

    asyncio.run(_run_scenario(scenario))


def test_idempotency_uniqueness_race_returns_only_exact_prior_usage(monkeypatch):
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        async with session_factory() as session:
            prior = await consume_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_DOCUMENT_SCAN,
                idempotency_key="scan:concurrent-retry",
                resource_type="artifact",
                resource_id="artifact-concurrent",
            )
            await session.commit()
            prior_id = prior.id

        original_find_existing = entitlement_service._find_existing_usage
        lookup_count = 0

        async def hide_until_unique_conflict(*args, **kwargs):
            nonlocal lookup_count
            lookup_count += 1
            if lookup_count <= 2:
                return None
            return await original_find_existing(*args, **kwargs)

        monkeypatch.setattr(
            entitlement_service,
            "_find_existing_usage",
            hide_until_unique_conflict,
        )
        async with session_factory() as session:
            duplicate = await consume_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_DOCUMENT_SCAN,
                idempotency_key="scan:concurrent-retry",
                resource_type="artifact",
                resource_id="artifact-concurrent",
            )
            assert duplicate.id == prior_id
            assert lookup_count >= 3
            await session.commit()

        lookup_count = 0
        async with session_factory() as session:
            with pytest.raises(EntitlementIdempotencyError):
                await consume_entitlement(
                    session,
                    buyer_id=buyer_id,
                    purchase_id=purchase_id,
                    vehicle_request_id=request_id,
                    capability=CAPABILITY_DOCUMENT_SCAN,
                    idempotency_key="scan:concurrent-retry",
                    resource_type="artifact",
                    resource_id="different-artifact",
                )

    asyncio.run(_run_scenario(scenario))


def test_deal_check_binds_workspace_and_enforces_five_scan_limit():
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        async with session_factory() as session:
            workspace = await consume_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_VEHICLE_WORKSPACE,
                idempotency_key=f"workspace:{request_id}",
                resource_type="vehicle_request",
                resource_id=str(request_id),
            )
            duplicate = await consume_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_VEHICLE_WORKSPACE,
                idempotency_key=f"workspace:{request_id}",
                resource_type="vehicle_request",
                resource_id=str(request_id),
            )
            assert duplicate.id == workspace.id

            for scan_number in range(1, 6):
                await consume_entitlement(
                    session,
                    buyer_id=buyer_id,
                    purchase_id=purchase_id,
                    vehicle_request_id=request_id,
                    capability=CAPABILITY_DOCUMENT_SCAN,
                    idempotency_key=f"scan:{scan_number}",
                    resource_type="artifact",
                    resource_id=f"artifact-{scan_number}",
                )

            resolution = await resolve_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_DOCUMENT_SCAN,
            )
            assert resolution.enabled is False
            assert resolution.used == 5
            assert resolution.remaining == 0
            assert resolution.reason == "exhausted"

            with pytest.raises(EntitlementExhaustedError):
                await consume_entitlement(
                    session,
                    buyer_id=buyer_id,
                    purchase_id=purchase_id,
                    vehicle_request_id=request_id,
                    capability=CAPABILITY_DOCUMENT_SCAN,
                    idempotency_key="scan:6",
                    resource_type="artifact",
                    resource_id="artifact-6",
                )
            await session.commit()

        async with session_factory() as session:
            purchase = await session.get(Purchase, purchase_id)
            usages = (
                await session.execute(
                    select(EntitlementUsage).where(
                        EntitlementUsage.purchase_id == purchase_id
                    )
                )
            ).scalars().all()
            assert purchase.vehicle_request_id == request_id
            assert purchase.entitlement_status == "active"
            assert purchase.scope_type == "vehicle_request"
            assert purchase.expected_provider_price_id == (
                "price_mock_deal_check_pass"
            )
            assert purchase.expected_livemode is False
            assert len(usages) == 6

    asyncio.run(_run_scenario(scenario))


def test_entitlements_remain_buyer_and_vehicle_request_scoped():
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory
        )
        async with session_factory() as session:
            other_buyer = Buyer(
                email="other@example.com",
                home_state="TX",
                subscription_tier="free",
            )
            session.add(other_buyer)
            await session.flush()
            other_request = VehicleRequest(
                buyer_id=other_buyer.id,
                purchase_state="TX",
                registration_state="TX",
                make="Honda",
                model="Accord",
                trim="LX",
                year_range="2026",
                msrp_cap=35000,
                target_otd=33000,
                finance_mode=FinanceMode.CASH,
                radius_miles=50,
            )
            session.add(other_request)
            await session.flush()

            with pytest.raises(EntitlementScopeError):
                await consume_entitlement(
                    session,
                    buyer_id=buyer_id,
                    purchase_id=purchase_id,
                    vehicle_request_id=other_request.id,
                    capability=CAPABILITY_VEHICLE_WORKSPACE,
                    idempotency_key="workspace:wrong-buyer",
                )

            await consume_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_VEHICLE_WORKSPACE,
                idempotency_key="workspace:owned",
            )
            with pytest.raises(EntitlementScopeError):
                await consume_entitlement(
                    session,
                    buyer_id=buyer_id,
                    purchase_id=purchase_id,
                    vehicle_request_id=other_request.id,
                    capability=CAPABILITY_CLOSING_SHIELD,
                    idempotency_key="closing:wrong-request",
                )

    asyncio.run(_run_scenario(scenario))


def test_package_capabilities_do_not_leak_between_products():
    async def scenario(session_factory):
        buyer_id, request_id, purchase_id = await _seed_buyer_request_and_purchase(
            session_factory,
            package_id="deal_check_pass",
        )
        async with session_factory() as session:
            autopilot = await resolve_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_AUTOPILOT_REQUEST,
            )
            closing = await resolve_entitlement(
                session,
                buyer_id=buyer_id,
                purchase_id=purchase_id,
                vehicle_request_id=request_id,
                capability=CAPABILITY_CLOSING_SHIELD,
            )
            assert autopilot.enabled is False
            assert autopilot.reason == "purchase_required"
            assert closing.enabled is True
            assert closing.limit is None

    asyncio.run(_run_scenario(scenario))
