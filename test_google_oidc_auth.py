import asyncio
import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from packages.db.models import AuthIdentity, AuditEvent, Buyer
from services.api.google_auth import BUYER_SESSION_COOKIE, reset_google_auth_caches
from services.api.main import app
from services.api.security import reset_rate_limit_store


ISSUER = "https://accounts.google.com"
CLIENT_ID = "google-client-id"
CLIENT_SECRET = "google-client-secret"
REDIRECT_URI = "https://api.otdzen.app/api/auth/google/callback"
KID = "google-test-key"


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _jwk(public_key) -> dict[str, str]:
    numbers = public_key.public_numbers()
    return {
        "kty": "RSA",
        "kid": KID,
        "use": "sig",
        "alg": "RS256",
        "n": _b64(numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")),
        "e": _b64(numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")),
    }


def _jwt(private_key, claims: dict[str, object]) -> str:
    header = {"alg": "RS256", "kid": KID, "typ": "JWT"}
    encoded_header = _b64(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_claims = _b64(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{encoded_header}.{encoded_claims}.{_b64(signature)}"


def _configure_google(monkeypatch, private_key) -> None:
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setenv("GOOGLE_OAUTH_REDIRECT_URI", REDIRECT_URI)
    monkeypatch.setenv("GOOGLE_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("GOOGLE_OIDC_AUTHORIZATION_ENDPOINT", f"{ISSUER}/authorize")
    monkeypatch.setenv("GOOGLE_OIDC_TOKEN_ENDPOINT", f"{ISSUER}/token")
    monkeypatch.setenv("GOOGLE_OIDC_JWKS_JSON", json.dumps({"keys": [_jwk(private_key.public_key())]}))
    monkeypatch.setenv("FRONTEND_URL", "https://otdzen.app")
    monkeypatch.setenv("AUTH_ALLOWED_ORIGINS", "https://otdzen.app,https://www.otdzen.app")
    monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "buyer-session-test-secret")
    monkeypatch.delenv("SESSION_COOKIE_DOMAIN", raising=False)
    reset_google_auth_caches()
    reset_rate_limit_store()


def _id_claims(*, subject: str = "google-subject-1", nonce: str) -> dict[str, object]:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "sub": subject,
        "aud": CLIENT_ID,
        "exp": now + 600,
        "iat": now,
        "nonce": nonce,
        "email": "buyer@example.com",
        "email_verified": True,
        "name": "Google Buyer",
        "picture": "https://lh3.googleusercontent.com/a/test",
    }


def _start_google(client: TestClient) -> tuple[str, str]:
    response = client.get("/api/auth/google/start", follow_redirects=False)
    assert response.status_code == 307

    parsed = urlparse(response.headers["location"])
    params = parse_qs(parsed.query)
    assert parsed.geturl().startswith(f"{ISSUER}/authorize?")
    assert params["client_id"] == [CLIENT_ID]
    assert params["redirect_uri"] == [REDIRECT_URI]
    assert params["scope"] == ["openid email profile"]
    assert params["code_challenge_method"] == ["S256"]
    return params["state"][0], params["nonce"][0]


def _patch_token_response(monkeypatch, id_token: str) -> dict[str, str]:
    captured_form: dict[str, str] = {}

    def fake_post_form_json(_url: str, form: dict[str, str]) -> dict[str, str]:
        captured_form.update(form)
        return {"token_type": "Bearer", "id_token": id_token}

    monkeypatch.setattr("services.api.google_auth._post_form_json", fake_post_form_json)
    return captured_form


def test_google_start_reports_missing_session_secret_as_service_unavailable(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_OAUTH_REDIRECT_URI", REDIRECT_URI)
    monkeypatch.setenv("GOOGLE_OIDC_AUTHORIZATION_ENDPOINT", f"{ISSUER}/authorize")
    monkeypatch.setenv("FRONTEND_URL", "https://otdzen.app")
    monkeypatch.setenv("AUTH_ALLOWED_ORIGINS", "https://otdzen.app,https://www.otdzen.app")
    monkeypatch.delenv("OTDZEN_BUYER_SESSION_SECRET", raising=False)
    monkeypatch.delenv("SESSION_COOKIE_SECRET", raising=False)
    reset_google_auth_caches()
    reset_rate_limit_store()

    response = _client().get("/api/auth/google/start", follow_redirects=False)

    assert response.status_code == 503
    assert response.json()["detail"] == "OTDZEN_BUYER_SESSION_SECRET is required in production"


async def _setup_db():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

    async def override_db():
        async with session_factory() as session:
            yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app.dependency_overrides[get_db] = override_db
    return engine, session_factory


def test_google_callback_rejects_state_mismatch(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_google(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            client = _client()
            _start_google(client)
            response = client.get(
                "/api/auth/google/callback?code=provider-code&state=wrong-state",
                follow_redirects=False,
            )

            assert response.status_code == 401
            assert response.json()["detail"] == "Google OAuth state is invalid"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        ({"iss": "https://issuer.example.com"}, "issuer"),
        ({"aud": "wrong-client"}, "audience"),
        ({"exp": 1}, "expired"),
        ({"nonce": "wrong-nonce"}, "nonce"),
    ],
)
def test_google_callback_rejects_invalid_id_token_claims(monkeypatch, overrides, detail):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_google(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            client = _client()
            state, nonce = _start_google(client)
            claims = {**_id_claims(nonce=nonce), **overrides}
            _patch_token_response(monkeypatch, _jwt(private_key, claims))

            response = client.get(
                f"/api/auth/google/callback?code=provider-code&state={state}",
                follow_redirects=False,
            )

            assert response.status_code == 401
            assert detail in response.json()["detail"]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_google_login_returns_existing_buyer_by_provider_subject(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_google(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            async with session_factory() as session:
                buyer = Buyer(
                    id=42,
                    email="buyer@example.com",
                    legal_name="Existing Buyer",
                    home_state="TX",
                    active=True,
                    subscription_tier="free",
                )
                identity = AuthIdentity(
                    buyer_id=42,
                    provider="google",
                    issuer=ISSUER,
                    subject="google-subject-1",
                    provider_subject="google-subject-1",
                    email="buyer@example.com",
                    email_verified=True,
                    name="Google Buyer",
                )
                session.add_all([buyer, identity])
                await session.commit()

            client = _client()
            state, nonce = _start_google(client)
            token = _jwt(private_key, _id_claims(subject="google-subject-1", nonce=nonce))
            captured_form = _patch_token_response(monkeypatch, token)

            response = client.get(
                f"/api/auth/google/callback?code=provider-code&state={state}",
                follow_redirects=False,
            )

            assert response.status_code == 303
            assert response.headers["location"] == "https://otdzen.app/dashboard"
            assert BUYER_SESSION_COOKIE in response.headers["set-cookie"]
            assert captured_form["grant_type"] == "authorization_code"
            assert captured_form["client_secret"] == CLIENT_SECRET
            assert captured_form["code_verifier"]

            me = client.get("/api/auth/me")
            assert me.status_code == 200
            assert me.json()["id"] == 42

            async with session_factory() as session:
                stored_identity = (
                    await session.execute(
                        select(AuthIdentity).where(
                            AuthIdentity.provider == "google",
                            AuthIdentity.subject == "google-subject-1",
                        )
                    )
                ).scalar_one()
                stored_buyer = await session.get(Buyer, 42)
                audits = (await session.execute(select(AuditEvent))).scalars().all()

                assert stored_identity.buyer_id == 42
                assert stored_identity.provider_subject == "google-subject-1"
                assert stored_identity.email_verified is True
                assert stored_identity.picture_url == "https://lh3.googleusercontent.com/a/test"
                assert stored_buyer is not None
                assert stored_buyer.legal_name == "Existing Buyer"
                assert [event.event_type for event in audits] == ["auth.login"]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_google_login_creates_new_buyer_and_me_session(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_google(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            client = _client()
            state, nonce = _start_google(client)
            token = _jwt(private_key, _id_claims(subject="new-google-subject", nonce=nonce))
            _patch_token_response(monkeypatch, token)

            response = client.get(
                f"/api/auth/google/callback?code=provider-code&state={state}",
                follow_redirects=False,
            )

            assert response.status_code == 303
            assert response.headers["location"] == "https://otdzen.app/intake"

            me = client.get("/api/auth/me")
            assert me.status_code == 200
            assert me.json()["email"] == "buyer@example.com"
            assert me.json()["legal_name"] == "Google Buyer"

            async with session_factory() as session:
                buyer = (await session.execute(select(Buyer))).scalar_one()
                identity = (await session.execute(select(AuthIdentity))).scalar_one()
                audits = (await session.execute(select(AuditEvent))).scalars().all()

                assert buyer.email == "buyer@example.com"
                assert buyer.password_hash is None
                assert identity.buyer_id == buyer.id
                assert identity.provider == "google"
                assert identity.subject == "new-google-subject"
                assert identity.provider_subject == "new-google-subject"
                assert identity.email_verified is True
                assert identity.name == "Google Buyer"
                assert identity.picture_url == "https://lh3.googleusercontent.com/a/test"
                assert [event.event_type for event in audits] == ["auth.buyer.created", "auth.login"]
                assert audits[-1].payload_json["created_buyer"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_google_logout_clears_session_cookie(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_google(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            client = _client()
            state, nonce = _start_google(client)
            token = _jwt(private_key, _id_claims(subject="logout-google-subject", nonce=nonce))
            _patch_token_response(monkeypatch, token)
            login = client.get(
                f"/api/auth/google/callback?code=provider-code&state={state}",
                follow_redirects=False,
            )
            assert login.status_code == 303

            logout = client.post("/api/auth/logout")

            assert logout.status_code == 200
            assert logout.json()["status"] == "signed_out"
            set_cookie = logout.headers["set-cookie"].lower()
            assert BUYER_SESSION_COOKIE in set_cookie
            assert "max-age=0" in set_cookie

            me = client.get("/api/auth/me")
            assert me.status_code == 401
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
