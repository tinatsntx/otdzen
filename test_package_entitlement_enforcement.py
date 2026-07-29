import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import (
    Artifact,
    Buyer,
    ClosingAudit,
    EntitlementUsage,
    Purchase,
    VehicleRequest,
)
from services.api.main import app, package_entitlement_enforcement_enabled
from services.billing.catalog import load_launch_pricing_catalog


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(
    buyer_id: int = 1,
    email: str = "buyer@example.com",
) -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": email,
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
    }


def test_entitlement_enforcement_follows_checkout_rollout(monkeypatch):
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
        "true",
    )
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "live")
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY",
        "sk_live_checkout",
    )
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        "whsec_live_checkout",
    )

    assert package_entitlement_enforcement_enabled(buyer_id=1) is False

    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "canary")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS", "1")
    assert package_entitlement_enforcement_enabled(buyer_id=1) is True
    assert package_entitlement_enforcement_enabled(buyer_id=2) is False

    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "public")
    assert package_entitlement_enforcement_enabled(buyer_id=2) is True


def test_entitlement_enforcement_can_remain_public_when_checkout_is_disabled(
    monkeypatch,
):
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
        "true",
    )
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ROLLOUT_MODE",
        "public",
    )
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "disabled")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "disabled")

    assert package_entitlement_enforcement_enabled(buyer_id=1) is True


def test_entitlement_enforcement_has_an_independent_canary(
    monkeypatch,
):
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
        "true",
    )
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ROLLOUT_MODE",
        "canary",
    )
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_CANARY_BUYER_IDS",
        "2",
    )
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "disabled")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "disabled")

    assert package_entitlement_enforcement_enabled(buyer_id=1) is False
    assert package_entitlement_enforcement_enabled(buyer_id=2) is True


def _request_payload(*, public_audit_session_id: str | None = None) -> dict:
    payload = {
        "purchase_state": "TX",
        "search_city": "Austin",
        "year_range": "2026",
        "make": "Toyota",
        "model": "Camry",
        "trim": "LE",
        "drivetrain": "FWD",
        "color_preferences": [],
        "option_constraints": [],
        "msrp_cap": 35000,
        "target_otd": 33000,
        "finance_mode": "cash",
        "radius_miles": 50,
    }
    if public_audit_session_id is not None:
        payload["public_audit_session_id"] = public_audit_session_id
    return payload


async def _engine_session():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, session_factory


async def _seed_buyer(
    session,
    *,
    buyer_id: int = 1,
    email: str = "buyer@example.com",
) -> Buyer:
    buyer = Buyer(
        id=buyer_id,
        email=email,
        legal_name=f"Buyer {buyer_id}",
        home_state="TX",
        active=True,
    )
    session.add(buyer)
    await session.flush()
    return buyer


async def _seed_request(session, *, buyer_id: int = 1) -> VehicleRequest:
    vehicle_request = VehicleRequest(
        id=buyer_id,
        buyer_id=buyer_id,
        purchase_state="TX",
        search_city="Austin",
        registration_state="TX",
        make="Toyota",
        model="Camry",
        trim="LE",
        year_range="2026",
        drivetrain="FWD",
        msrp_cap=35000,
        target_otd=33000,
        finance_mode=FinanceMode.CASH,
        radius_miles=50,
        status=RequestStatus.AWAITING_QUOTES,
    )
    session.add(vehicle_request)
    await session.flush()
    return vehicle_request


async def _seed_paid_purchase(
    session,
    *,
    buyer_id: int,
    package_id: str,
    vehicle_request_id: int | None = None,
) -> Purchase:
    catalog = load_launch_pricing_catalog()
    package = catalog.get_package(package_id)
    purchase = Purchase(
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
        package_id=package.package_id,
        package_catalog_version=catalog.version,
        package_snapshot_json=package.snapshot(),
        scope_type=package.entitlements.scope_type,
        provider="stripe",
        expected_provider_price_id=f"price_mock_{package.package_id}",
        expected_livemode=False,
        status="paid",
        entitlement_status="active" if vehicle_request_id is not None else "available",
        mode="mock",
        amount_cents=package.price_cents,
        currency=package.currency,
        idempotency_key=f"purchase:{buyer_id}:{package.package_id}",
        paid_at=utc_now(),
    )
    session.add(purchase)
    await session.flush()
    return purchase


def test_enabled_mode_keeps_public_audit_import_free_and_single_claim(
    monkeypatch,
):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

        async def no_background_source(*_args, **_kwargs):
            return None

        try:
            async with session_factory() as session:
                await _seed_buyer(session)
                await _seed_buyer(
                    session,
                    buyer_id=2,
                    email="other@example.com",
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
            monkeypatch.setenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                "true",
            )
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            monkeypatch.setattr(
                "services.api.main.vehicle_catalog_service.is_supported_model",
                supported_model,
            )
            monkeypatch.setattr(
                "services.api.main.source_created_vehicle_request_background",
                no_background_source,
            )
            client = _client()

            audit_response = client.post(
                "/api/public/quote-audit",
                data={
                    "raw_text": (
                        "2026 Toyota Camry LE sale price $31,500 "
                        "doc fee $225 tax $1,900 registration $175 OTD $33,800"
                    )
                },
            )
            assert audit_response.status_code == 200
            session_id = audit_response.json()["audit_session_id"]

            first = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json=_request_payload(public_audit_session_id=session_id),
            )
            retry = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json=_request_payload(public_audit_session_id=session_id),
            )
            other_buyer = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(2, "other@example.com"),
                json=_request_payload(public_audit_session_id=session_id),
            )
            ordinary_unpaid = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(2, "other@example.com"),
                json=_request_payload(),
            )

            assert first.status_code == 200
            assert retry.status_code == 200
            assert retry.json()["id"] == first.json()["id"]
            assert other_buyer.status_code == 409
            assert ordinary_unpaid.status_code == 402
            assert ordinary_unpaid.json()["detail"]["code"] == "entitlement_required"

            async with session_factory() as session:
                requests = (
                    await session.execute(select(VehicleRequest))
                ).scalars().all()
                usages = (
                    await session.execute(select(EntitlementUsage))
                ).scalars().all()
                assert len(requests) == 1
                assert usages == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_enabled_mode_consumes_one_workspace_and_denies_the_next(
    monkeypatch,
):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

        async def no_background_source(*_args, **_kwargs):
            return None

        try:
            async with session_factory() as session:
                await _seed_buyer(session)
                purchase = await _seed_paid_purchase(
                    session,
                    buyer_id=1,
                    package_id="deal_check_pass",
                )
                purchase_id = purchase.id
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
            monkeypatch.setenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                "true",
            )
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            monkeypatch.setattr(
                "services.api.main.vehicle_catalog_service.is_supported_model",
                supported_model,
            )
            monkeypatch.setattr(
                "services.api.main.source_created_vehicle_request_background",
                no_background_source,
            )
            client = _client()

            first = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json=_request_payload(),
            )
            second = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json=_request_payload(),
            )

            assert first.status_code == 200
            assert second.status_code == 402
            assert second.json()["detail"]["code"] == "entitlement_exhausted"

            async with session_factory() as session:
                usages = (
                    await session.execute(
                        select(EntitlementUsage).where(
                            EntitlementUsage.purchase_id == purchase_id,
                            EntitlementUsage.capability == "vehicle_workspace",
                        )
                    )
                ).scalars().all()
                purchase = await session.get(Purchase, purchase_id)
                assert len(usages) == 1
                assert usages[0].resource_type == "vehicle_request"
                assert usages[0].resource_id == str(first.json()["id"])
                assert purchase.vehicle_request_id == first.json()["id"]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_enabled_mode_gates_scans_and_closing_audits_idempotently(
    monkeypatch,
):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed_buyer(session)
                vehicle_request = await _seed_request(session)
                purchase = await _seed_paid_purchase(
                    session,
                    buyer_id=1,
                    package_id="deal_check_pass",
                    vehicle_request_id=vehicle_request.id,
                )
                purchase_id = purchase.id
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
            monkeypatch.setenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                "true",
            )
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            client = _client()
            quote_text = (
                "MSRP $35,000. Selling price $31,500. Doc fee $225. "
                "Sales tax $1,900. Title and registration $175. OTD $33,800."
            )

            upload = client.post(
                "/api/uploads",
                headers=_buyer_headers(),
                files={"file": ("quote.txt", quote_text, "text/plain")},
                data={"vehicle_request_id": "1", "parse_quote": "true"},
            )
            assert upload.status_code == 200
            artifact_id = upload.json()["artifact"]["id"]

            reparsed = client.post(
                "/api/quotes/parse",
                headers=_buyer_headers(),
                json={"upload_artifact_id": artifact_id},
            )
            assert reparsed.status_code == 200

            closing = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                files={
                    "file": (
                        "worksheet.txt",
                        (
                            "Customer cash due on delivery $33,800\n"
                            "Doc fee $225\nSales tax $1,900\n"
                        ),
                        "text/plain",
                    )
                },
                data={"expected_total_due": "33800"},
            )
            assert closing.status_code == 200

            async with session_factory() as session:
                usages = (
                    await session.execute(
                        select(EntitlementUsage)
                        .where(EntitlementUsage.purchase_id == purchase_id)
                        .order_by(EntitlementUsage.id.asc())
                    )
                ).scalars().all()
                artifact_scans = [
                    usage
                    for usage in usages
                    if usage.capability == "document_scan"
                    and usage.resource_type == "artifact"
                ]
                closing_scans = [
                    usage
                    for usage in usages
                    if usage.capability == "document_scan"
                    and usage.resource_type == "closing_audit"
                ]
                closing_entitlements = [
                    usage
                    for usage in usages
                    if usage.capability == "closing_shield"
                ]
                assert len(artifact_scans) == 1
                assert artifact_scans[0].resource_id == artifact_id
                assert len(closing_scans) == 1
                assert len(closing_entitlements) == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_enabled_mode_denies_scans_and_closing_without_purchase(
    monkeypatch,
):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed_buyer(session)
                await _seed_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
            monkeypatch.setenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                "true",
            )
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            client = _client()

            upload = client.post(
                "/api/uploads",
                headers=_buyer_headers(),
                files={
                    "file": (
                        "quote.txt",
                        "Selling price $31,500. Tax $1,900. OTD $33,800.",
                        "text/plain",
                    )
                },
                data={"vehicle_request_id": "1", "parse_quote": "true"},
            )
            closing = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                files={
                    "file": (
                        "worksheet.txt",
                        "Customer cash due on delivery $33,800",
                        "text/plain",
                    )
                },
                data={"expected_total_due": "33800"},
            )

            assert upload.status_code == 402
            assert upload.json()["detail"]["code"] == "entitlement_required"
            assert closing.status_code == 402
            assert closing.json()["detail"]["code"] == "entitlement_required"

            async with session_factory() as session:
                artifacts = (
                    await session.execute(select(Artifact))
                ).scalars().all()
                audits = (
                    await session.execute(select(ClosingAudit))
                ).scalars().all()
                usages = (
                    await session.execute(select(EntitlementUsage))
                ).scalars().all()
                assert artifacts == []
                assert audits == []
                assert usages == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_disabled_mode_is_legacy_non_breaking_and_autopilot_uses_its_own_gate(
    monkeypatch,
):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed_buyer(session)
                await _seed_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "true")
            client = _client()

            monkeypatch.delenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                raising=False,
            )
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
            upload = client.post(
                "/api/uploads",
                headers=_buyer_headers(),
                files={
                    "file": (
                        "quote.txt",
                        "Selling price $31,500. Tax $1,900. OTD $33,800.",
                        "text/plain",
                    )
                },
                data={"vehicle_request_id": "1", "parse_quote": "true"},
            )
            assert upload.status_code == 200

            monkeypatch.setenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                "true",
            )
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "disabled")
            disabled_checkout_upload = client.post(
                "/api/uploads",
                headers=_buyer_headers(),
                files={
                    "file": (
                        "quote-2.txt",
                        "Selling price $31,250. Tax $1,875. OTD $33,500.",
                        "text/plain",
                    )
                },
                data={"vehicle_request_id": "1", "parse_quote": "true"},
            )
            assert disabled_checkout_upload.status_code == 200

            monkeypatch.setenv(
                "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
                "false",
            )
            monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
            autopilot = client.post(
                "/api/vehicle-requests/1/request-autopilot",
                headers=_buyer_headers(),
            )
            assert autopilot.status_code == 200

            async with session_factory() as session:
                usages = (
                    await session.execute(select(EntitlementUsage))
                ).scalars().all()
                assert usages == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
