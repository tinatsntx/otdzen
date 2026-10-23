"""Exercise direct cookie admission and object permissions against synthetic records."""
import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import GateStatus, GateType, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, Buyer, OperatorUser, VehicleRequest
from services.api import main, security
from services.api.google_auth import BUYER_SESSION_COOKIE, _signed_json_token, create_buyer_session_token
from test_operator_token_and_health import SESSION_SECRET, mint_operator_token


@asynccontextmanager
async def isolated_api(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory() as db:
        for index in (1, 2):
            db.add(Buyer(id=index, email=f"buyer{index}@example.com", legal_name=f"Buyer {index}", active=True, session_version=2))
            db.add(VehicleRequest(id=index, buyer_id=index, make="Toyota", model="Camry", status=RequestStatus.SOURCING))
            db.add(ApprovalGate(id=index, buyer_id=index, vehicle_request_id=index,
                                gate_type=GateType.OTHER, summary="Synthetic approval", status=GateStatus.PENDING))
            db.add(OperatorUser(id=index, email=f"operator{index}@example.com", name=f"Operator {index}",
                                role="operator", password_hash="unused", active=True, session_version=2))
        await db.commit()

    async def override_db():
        async with factory() as db:
            yield db

    async def compare_rows(_db, vehicle_request):
        return [{"vehicle_request_id": vehicle_request.id, "clean_otd": 100.0}]

    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "boundary-test-key")
    monkeypatch.setenv("OTDZEN_OPERATOR_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setattr(security, "AsyncSessionLocal", factory)
    monkeypatch.setattr(main, "build_compare_rows", compare_rows)
    main.app.dependency_overrides[get_db] = override_db
    security.reset_rate_limit_store()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(main.app), base_url="https://api.otdzen.app") as client:
            yield client, factory
    finally:
        main.app.dependency_overrides.clear()
        await engine.dispose()


def operator_headers(**token_options):
    return {
        "x-otdzen-internal-key": "boundary-test-key",
        "x-otdzen-operator-email": "operator1@example.com",
        "x-otdzen-operator-role": "operator",
        "x-otdzen-operator-session-version": "2",
        "x-otdzen-operator-token": mint_operator_token(email="operator1@example.com", role="operator", **{"session_version": 2, **token_options}),
    }


async def set_buyer_cookie(client, factory, *, version=2):
    async with factory() as db:
        buyer = await db.get(Buyer, 1)
        buyer.session_version = version
        client.cookies.set(BUYER_SESSION_COOKIE, create_buyer_session_token(buyer))


@pytest.mark.parametrize("forged", [False, True])
@pytest.mark.parametrize("lifecycle", ["stale", "inactive", "deleted", "expired", "tampered", "absent"])
def test_invalid_buyer_never_becomes_an_operator(monkeypatch, forged, lifecycle):
    async def run():
        async with isolated_api(monkeypatch) as (client, factory):
            await set_buyer_cookie(client, factory, version=1 if lifecycle == "stale" else 2)
            if lifecycle in {"inactive", "deleted"}:
                async with factory() as db:
                    buyer = await db.get(Buyer, 1)
                    if lifecycle == "inactive":
                        buyer.active = False
                    else:
                        await db.delete(buyer)
                    await db.commit()
            elif lifecycle == "expired":
                client.cookies.set(BUYER_SESSION_COOKIE, _signed_json_token({"id": 1, "sessionVersion": 2, "exp": 1}))
            elif lifecycle == "tampered":
                client.cookies.set(BUYER_SESSION_COOKIE, client.cookies.get(BUYER_SESSION_COOKIE) + "x")
            elif lifecycle == "absent":
                client.cookies.clear()
            headers = {"x-otdzen-operator-email": "operator1@example.com", "x-otdzen-operator-role": "operator"} if forged else {}
            for path in ("/api/compare-board", "/api/vehicle-requests", "/api/vehicle-requests/2/approvals", "/api/approvals", "/api/dashboard/stats", "/api/audit-events"):
                response = await client.get(path, headers=headers)
                assert response.status_code in {401, 403}, (lifecycle, path, response.text)
            for suffix, body in (("resolve", {"action": "approve"}), ("approve", {}), ("reject", {})):
                response = await client.post(f"/api/approvals/2/{suffix}", headers=headers, json=body)
                assert response.status_code in {401, 403}, response.text
            async with factory() as db:
                assert (await db.get(ApprovalGate, 2)).status == GateStatus.PENDING
    asyncio.run(run())


@pytest.mark.parametrize("transport", ["direct_cookie", "proxy_headers"])
def test_valid_buyer_keeps_own_records_and_approval_permissions(monkeypatch, transport):
    async def run():
        async with isolated_api(monkeypatch) as (client, factory):
            headers = {}
            if transport == "direct_cookie":
                await set_buyer_cookie(client, factory)
                # Untrusted identity assertions cannot widen an authenticated buyer's scope.
                headers["x-otdzen-operator-email"] = "operator1@example.com"
                headers["x-otdzen-buyer-id"] = "2"
            else:
                headers = {"x-otdzen-internal-key": "boundary-test-key", "x-otdzen-buyer-id": "1",
                           "x-otdzen-buyer-email": "buyer1@example.com", "x-otdzen-buyer-session-version": "2"}
            assert (await client.get("/api/auth/me", headers=headers)).json()["id"] == 1
            own = await client.get("/api/vehicle-requests/1/approvals", headers=headers)
            assert own.status_code == 200 and [row["id"] for row in own.json()] == [1]
            assert (await client.get("/api/vehicle-requests/2/approvals", headers=headers)).status_code == 404
            board = await client.get("/api/compare-board", headers=headers)
            assert board.status_code == 200 and [row["vehicle_request_id"] for row in board.json()] == [1]
            approvals = await client.get("/api/approvals", headers=headers)
            assert approvals.status_code == 200 and [row["id"] for row in approvals.json()] == [1]
            assert (await client.post("/api/approvals/2/resolve", headers=headers, json={"action": "approve"})).status_code == 404
            assert (await client.post("/api/approvals/1/resolve", headers=headers, json={"action": "approve"})).status_code == 200
            async with factory() as db:
                assert (await db.get(ApprovalGate, 1)).status == GateStatus.APPROVED
                assert (await db.get(ApprovalGate, 2)).status == GateStatus.PENDING
    asyncio.run(run())


def test_valid_operator_is_independent_of_stale_buyer_cookie(monkeypatch):
    async def run():
        async with isolated_api(monkeypatch) as (client, factory):
            await set_buyer_cookie(client, factory, version=1)
            headers = operator_headers()
            for path in ("/api/vehicle-requests/2/approvals", "/api/approvals", "/api/dashboard/stats"):
                assert (await client.get(path, headers=headers)).status_code == 200
            board = await client.get("/api/compare-board", headers=headers)
            assert board.status_code == 200 and {row["vehicle_request_id"] for row in board.json()} == {1, 2}
            assert (await client.post("/api/approvals/2/resolve", headers=headers, json={"action": "reject"})).status_code == 200
    asyncio.run(run())


@pytest.mark.parametrize("credentials", ["buyer", "stale_buyer", "absent", "internal_only", "forged", "stale_operator", "expired_operator", "valid_operator"])
def test_logout_requires_the_presented_operator_and_cannot_select_another(monkeypatch, credentials):
    async def run():
        async with isolated_api(monkeypatch) as (client, factory):
            headers = {}
            if credentials in {"buyer", "stale_buyer", "forged"}:
                await set_buyer_cookie(client, factory, version=1 if credentials == "stale_buyer" else 2)
            if credentials == "forged":
                headers = {"x-otdzen-operator-email": "operator1@example.com", "x-otdzen-operator-role": "operator"}
            elif credentials == "internal_only":
                headers = {"x-otdzen-internal-key": "boundary-test-key"}
            elif credentials.endswith("operator"):
                options = {"session_version": 1} if credentials == "stale_operator" else {"exp_offset": -1} if credentials == "expired_operator" else {}
                headers = operator_headers(**options)
            response = await client.post("/api/operator-auth/logout", headers=headers, json={"email": "operator2@example.com"})
            assert response.status_code in {401, 403}, response.text
            async with factory() as db:
                assert (await db.get(OperatorUser, 2)).session_version == 2
                assert (await db.get(OperatorUser, 1)).session_version == 2
            if credentials == "valid_operator":
                response = await client.post("/api/operator-auth/logout", headers=headers, json={"email": "operator1@example.com"})
                assert response.status_code == 200, response.text
                async with factory() as db:
                    assert (await db.get(OperatorUser, 1)).session_version == 3
                assert (await client.get("/api/approvals", headers=headers)).status_code == 403
    asyncio.run(run())


def test_internal_key_alone_cannot_select_all_tenants(monkeypatch):
    async def run():
        async with isolated_api(monkeypatch) as (client, _factory):
            headers = {"x-otdzen-internal-key": "boundary-test-key"}
            assert (await client.get("/api/compare-board", headers=headers)).status_code == 401
    asyncio.run(run())
