"""Native login grants must fail closed before issuing an existing buyer cookie."""
import asyncio
import hashlib
import secrets
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from packages.db.mobile_models import MobileLoginGrant
from packages.db.models import Buyer
from services.api.google_auth import _signed_json_token, buyer_session_payload_from_token
from services.api.mobile_auth import MOBILE_COOKIE, native_login_response, pkce_challenge, router


@pytest.mark.parametrize("failure", [None, "verifier", "expired", "revoked", "inactive", "unknown"])
def test_exchange_is_one_time_and_preserves_buyer_boundary(monkeypatch, failure):
    monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "isolated-mobile-session-secret")
    monkeypatch.setenv("FRONTEND_URL", "https://otdzen.app")

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        code = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(32)
        async with factory() as db:
            buyer = Buyer(email="native@otdzen.test", legal_name="Native Buyer", home_state="TX", active=failure != "inactive", session_version=2 if failure == "revoked" else 1)
            db.add(buyer)
            await db.flush()
            buyer_id = buyer.id
            db.add(MobileLoginGrant(code_hash=hashlib.sha256(code.encode()).hexdigest(),
                                   code_challenge=pkce_challenge(verifier), buyer_id=buyer.id,
                                   session_version=1, expires_at=int(time.time()) + (-1 if failure == "expired" else 90)))
            await db.commit()
        app = FastAPI()
        app.include_router(router)
        async def override_db():
            async with factory() as db:
                yield db
        app.dependency_overrides[get_db] = override_db
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="https://api.otdzen.app") as client:
                body = {"code": secrets.token_urlsafe(32) if failure == "unknown" else code,
                        "code_verifier": secrets.token_urlsafe(32) if failure == "verifier" else verifier}
                response = await client.post("/api/auth/mobile/exchange", json=body)
                if failure:
                    assert response.status_code == 401
                    assert "set-cookie" not in response.headers
                else:
                    assert response.status_code == 200
                    assert response.json()["id"] == buyer_id
                    assert response.headers["cache-control"] == "no-store"
                    token = response.cookies.get("otdzen_buyer_session")
                    assert buyer_session_payload_from_token(token)["id"] == buyer_id
                    assert "HttpOnly" in response.headers["set-cookie"]
                    assert "Secure" in response.headers["set-cookie"]
                    assert (await client.post("/api/auth/mobile/exchange", json=body)).status_code == 401
                if failure == "verifier":
                    # A wrong verifier cannot consume the legitimate client's grant.
                    body["code_verifier"] = verifier
                    assert (await client.post("/api/auth/mobile/exchange", json=body)).status_code == 200
        finally:
            await engine.dispose()
    asyncio.run(run())


@pytest.mark.parametrize("provider", ["google", "apple"])
def test_start_and_authenticated_handoff(monkeypatch, provider):
    monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "isolated-mobile-session-secret")
    monkeypatch.setenv("FRONTEND_URL", "https://otdzen.app")
    monkeypatch.setenv("SESSION_COOKIE_DOMAIN", ".otdzen.app")

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        app = FastAPI(); app.include_router(router)
        verifier = secrets.token_urlsafe(32); state = secrets.token_urlsafe(32)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="https://api.otdzen.app") as client:
            result = await client.get("/api/auth/mobile/start", params={"provider": provider, "state": state, "code_challenge": pkce_challenge(verifier)})
            assert result.status_code == 303
            assert result.headers["location"] == f"/api/auth/{provider}/start"
            assert "SameSite=none" in result.headers["set-cookie"]
            assert "HttpOnly" in result.headers["set-cookie"]
            marker = result.cookies.get(MOBILE_COOKIE)
        request = Request({"type": "http", "method": "GET", "path": f"/api/auth/{provider}/callback", "headers": [(b"cookie", f"{MOBILE_COOKIE}={marker}".encode())]})
        async with factory() as db:
            buyer = Buyer(email="handoff@otdzen.test", legal_name="Handoff Buyer", active=True, session_version=1)
            db.add(buyer); await db.commit()
            result = await native_login_response(request, buyer, db, provider=provider)
            location = urlparse(result.headers["location"])
            assert location.scheme == "app.otdzen.ios" and location.netloc == "auth"
            query = parse_qs(location.query)
            assert query["state"] == [state]
            assert set(query) == {"code", "state"}
            assert "otdzen_buyer_session" not in result.headers.get("set-cookie", "")
            assert result.headers["referrer-policy"] == "no-referrer"
        await engine.dispose()
    asyncio.run(run())


@pytest.mark.parametrize("marker", ["tampered", "expired", "wrong_provider"])
def test_handoff_rejects_invalid_marker(monkeypatch, marker):
    from fastapi import HTTPException
    monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "isolated-mobile-session-secret")
    value = _signed_json_token({"purpose": "mobile_login", "provider": "apple" if marker == "wrong_provider" else "google",
                                "challenge": "a" * 43, "state": "s" * 43,
                                "exp": int(time.time()) + (-10 if marker == "expired" else 600)})
    if marker == "tampered": value += "x"
    request = Request({"type": "http", "method": "GET", "path": "/", "headers": [(b"cookie", f"{MOBILE_COOKIE}={value}".encode())]})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(native_login_response(request, Buyer(id=1), None, provider="google"))
    assert exc.value.status_code == 401


def test_exchange_rejects_cross_origin(monkeypatch):
    monkeypatch.setenv("AUTH_ALLOWED_ORIGINS", "https://otdzen.app")
    async def run():
        app = FastAPI(); app.include_router(router)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="https://api.otdzen.app") as client:
            result = await client.post("/api/auth/mobile/exchange", headers={"Origin": "https://attacker.example"}, json={"code": "a" * 43, "code_verifier": "v" * 43})
            assert result.status_code == 403
    asyncio.run(run())


@pytest.mark.parametrize("provider", ["google", "apple"])
def test_real_provider_callback_routes_to_native_exchange(monkeypatch, provider):
    """Use signed test ID tokens through the real provider callback handlers."""
    import importlib
    from cryptography.hazmat.primitives.asymmetric import rsa
    from services.api.main import app

    fixtures = importlib.import_module(f"test_{provider}_oidc_auth")

    async def run():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        getattr(fixtures, f"_configure_{provider}")(monkeypatch, private_key)
        monkeypatch.setenv("SESSION_COOKIE_DOMAIN", ".otdzen.app")
        engine, _ = await fixtures._setup_db()
        try:
            client = fixtures._client()
            verifier = secrets.token_urlsafe(32)
            native_state = secrets.token_urlsafe(32)
            start = client.get("/api/auth/mobile/start", params={"provider": provider,
                "code_challenge": pkce_challenge(verifier), "state": native_state}, follow_redirects=False)
            assert start.status_code == 303
            oauth_state, nonce = getattr(fixtures, f"_start_{provider}")(client)
            fixtures._patch_token_response(monkeypatch, fixtures._jwt(private_key, fixtures._id_claims(nonce=nonce)))
            callback = f"/api/auth/{provider}/callback"
            if provider == "apple":
                response = client.post(callback, data={"code": "provider-code", "state": oauth_state}, follow_redirects=False)
            else:
                response = client.get(callback, params={"code": "provider-code", "state": oauth_state}, follow_redirects=False)
            assert response.status_code == 303
            location = urlparse(response.headers["location"])
            assert location.scheme == "app.otdzen.ios" and location.netloc == "auth"
            params = parse_qs(location.query)
            assert params["state"] == [native_state]
            assert client.cookies.get("otdzen_buyer_session") is None
            assert client.get("/api/auth/me").status_code == 401
            body = {"code": params["code"][0], "code_verifier": verifier}
            exchanged = client.post("/api/auth/mobile/exchange", json=body)
            assert exchanged.status_code == 200
            assert client.get("/api/auth/me").json()["email"] == "buyer@example.com"
            assert client.post("/api/auth/mobile/exchange", json=body).status_code == 401
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()
    asyncio.run(run())
