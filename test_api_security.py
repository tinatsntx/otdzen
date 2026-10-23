from types import SimpleNamespace

from fastapi.testclient import TestClient

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.models import Buyer
from packages.db.database import Base, get_db
from services.api.google_auth import BUYER_SESSION_COOKIE, create_buyer_session_token
from services.api.main import app
from services.api import security
from services.api.security import _authorize_request, _client_ip, _rate_limit_for_request


class _DummyResult:
    def scalars(self):
        return self

    def all(self):
        return []


class _DummySession:
    async def execute(self, *_args, **_kwargs):
        return _DummyResult()


async def _fake_db():
    yield _DummySession()


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _local_client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def test_health_remains_public(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")

    client = _client()
    response = client.get("/health")

    # Public means reachable without credentials — the payload may report the
    # database as unavailable in test environments that have no DB configured.
    assert response.status_code in {200, 503}
    assert "status" in response.json()


def test_api_routes_require_internal_key(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")

    client = _client()
    response = client.get("/api/vehicle-requests")

    assert response.status_code == 403


def test_api_routes_allow_internal_key(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    app.dependency_overrides[get_db] = _fake_db

    try:
        client = _client()
        response = client.get(
            "/api/vehicle-requests",
            headers={"x-otdzen-internal-key": "topsecret"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Buyer authentication required"
    finally:
        app.dependency_overrides.clear()


def test_buyer_session_cannot_forge_operator_headers(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            async with factory() as db:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", active=True)
                db.add(buyer)
                await db.commit()
                token = create_buyer_session_token(buyer)
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr(security, "AsyncSessionLocal", factory)
            client = _client()
            client.cookies.set(BUYER_SESSION_COOKIE, token, domain="api.otdzen.app")
            response = client.get(
                "/api/admin/autopilot-execution-providers",
                headers={
                    "x-otdzen-operator-email": "admin@otdzen.app",
                    "x-otdzen-operator-name": "Forged Admin",
                    "x-otdzen-operator-role": "admin",
                },
            )
            assert response.status_code == 403
            assert response.json()["detail"] == "Operator access required"
        finally:
            await engine.dispose()

    import asyncio
    asyncio.run(scenario())


def test_internal_buyer_headers_reject_inactive_and_stale_sessions(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        active=False,
                        session_version=2,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            response = _client().get(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-session-version": "1",
                },
            )
            assert response.status_code == 401
            assert response.json()["detail"] == "Buyer authentication required"

            async with session_factory() as session:
                buyer = await session.get(Buyer, 1)
                assert buyer is not None
                buyer.active = True
                await session.commit()

            stale_response = _client().get(
                "/api/vehicle-requests",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-session-version": "1",
                },
            )
            assert stale_response.status_code == 401
            assert stale_response.json()["detail"] == "Buyer authentication required"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    import asyncio

    asyncio.run(scenario())


def test_internal_buyer_headers_authorize_auth_me_and_reject_invalid_assertions(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        active=True,
                        session_version=3,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            response = _client().get(
                "/api/auth/me",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-session-version": "3",
                },
            )

            assert response.status_code == 200
            assert response.json()["id"] == 1
            assert response.json()["email"] == "buyer@example.com"

            mismatched_email_response = _client().get(
                "/api/auth/me",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "attacker@example.com",
                    "x-otdzen-buyer-session-version": "3",
                },
            )
            assert mismatched_email_response.status_code == 401

            async with session_factory() as session:
                buyer = await session.get(Buyer, 1)
                assert buyer is not None
                buyer.session_version = 4
                await session.commit()

            stale_response = _client().get(
                "/api/auth/me",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-session-version": "3",
                },
            )
            assert stale_response.status_code == 401

            async with session_factory() as session:
                buyer = await session.get(Buyer, 1)
                assert buyer is not None
                buyer.active = False
                buyer.session_version = 3
                await session.commit()

            inactive_response = _client().get(
                "/api/auth/me",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-session-version": "3",
                },
            )
            assert inactive_response.status_code == 401
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    import asyncio

    asyncio.run(scenario())


def test_buyer_logout_revokes_a_copied_session_cookie(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                buyer = Buyer(
                    id=1,
                    email="buyer@example.com",
                    legal_name="Buyer",
                    active=True,
                    session_version=1,
                )
                session.add(buyer)
                await session.commit()
                copied_token = create_buyer_session_token(buyer)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "buyer-session-secret")
            client = _client()
            client.cookies.set(
                BUYER_SESSION_COOKIE,
                copied_token,
                domain="api.otdzen.app",
            )
            logout = client.post("/api/auth/logout")
            assert logout.status_code == 200

            replay = _client()
            replay.cookies.set(
                BUYER_SESSION_COOKIE,
                copied_token,
                domain="api.otdzen.app",
            )
            replay_response = replay.get("/api/auth/me")
            assert replay_response.status_code == 401

            async with session_factory() as session:
                buyer = await session.get(Buyer, 1)
                assert buyer is not None
                assert buyer.session_version == 2
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    import asyncio

    monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "buyer-session-secret")
    asyncio.run(scenario())


def test_api_routes_reject_unkeyed_nonlocal_fallback(monkeypatch):
    monkeypatch.delenv("OTDZEN_API_INTERNAL_KEY", raising=False)

    client = _client()
    response = client.get("/api/vehicle-requests", headers={"origin": "https://otdzen.app"})

    assert response.status_code == 403


def test_unkeyed_local_fallback_does_not_trust_spoofed_host(monkeypatch):
    monkeypatch.delenv("OTDZEN_API_INTERNAL_KEY", raising=False)
    request = SimpleNamespace(
        headers={"origin": "https://otdzen.app"},
        url=SimpleNamespace(path="/api/vehicle-requests", hostname="localhost"),
        client=SimpleNamespace(host="203.0.113.45"),
    )

    assert _authorize_request(request) is False


def test_api_routes_allow_unkeyed_local_development_origin(monkeypatch):
    monkeypatch.delenv("OTDZEN_API_INTERNAL_KEY", raising=False)
    app.dependency_overrides[get_db] = _fake_db

    try:
        client = _local_client()
        response = client.get("/api/vehicle-requests", headers={"origin": "http://localhost:3000"})

        assert response.status_code == 401
        assert response.json()["detail"] == "Buyer authentication required"
    finally:
        app.dependency_overrides.clear()


def test_client_ip_ignores_forwarded_for_from_untrusted_peer():
    request = SimpleNamespace(
        headers={"x-forwarded-for": "198.51.100.20"},
        client=SimpleNamespace(host="203.0.113.45"),
    )

    assert _client_ip(request) == "203.0.113.45"


def test_client_ip_uses_forwarded_for_from_trusted_proxy():
    request = SimpleNamespace(
        headers={"x-forwarded-for": "198.51.100.20, 10.0.0.8"},
        client=SimpleNamespace(host="10.0.0.9"),
    )

    assert _client_ip(request) == "198.51.100.20"


def test_operator_login_uses_authentication_rate_limit(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTH_WRITE_RATE_LIMIT", "7")
    monkeypatch.setenv("OTDZEN_WRITE_RATE_LIMIT", "31")

    assert _rate_limit_for_request("/api/operator-auth/login", "POST") == 7


def test_public_quote_audit_route_is_public(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")

    client = _client()
    response = client.post(
        "/api/public/quote-audit",
        data={"raw_text": "2026 Lexus LX 600 Luxury sale price $116,950 doc fee $225 tax $8,100 registration $425 OTD $125,700"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["totals"]["quoted_otd"] == 125700
    assert payload["verdict"] in {"clean_enough", "flagged", "needs_clarification"}


def test_launch_interest_route_is_public_but_rate_limited(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().post(
                "/api/launch-interest",
                json={
                    "email": "security@example.com",
                    "package_id": "autopilot_buy",
                    "zip_or_state": "TX",
                },
            )

            assert response.status_code == 200
            assert response.headers["x-ratelimit-limit"]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    import asyncio

    asyncio.run(scenario())


def test_webhook_requires_secret_when_configured(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.setenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "webhooksecret")

    client = _client()
    response = client.post("/api/webhooks/inbound-email", json={"to": "reply+1@example.com"})

    assert response.status_code == 403


def test_webhook_fails_closed_when_secret_is_unset(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.delenv("OTDZEN_INBOUND_WEBHOOK_SECRET", raising=False)

    client = _client()
    response = client.post("/api/webhooks/inbound-email", json={"to": "reply+1@example.com"})

    assert response.status_code == 403
