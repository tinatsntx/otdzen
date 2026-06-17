import asyncio
import base64
import json
from io import BytesIO
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from packages.db.models import AuthIdentity, AuditEvent, Buyer
from services.api.google_auth import BUYER_SESSION_COOKIE
from services.api.apple_auth import APPLE_OAUTH_COOKIE, build_apple_client_secret, reset_apple_auth_caches
from services.api.main import app
from services.api.security import reset_rate_limit_store


ISSUER = "https://appleid.apple.com"
CLIENT_ID = "com.otdzen.web.login"
TEAM_ID = "QF8ZNP3F9Y"
KEY_ID = "apple-client-secret-key"
REDIRECT_URI = "https://api.otdzen.app/api/auth/apple/callback"
KID = "apple-id-token-key"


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


def _apple_private_key_pem() -> str:
    private_key = ec.generate_private_key(ec.SECP256R1())
    return private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def _configure_apple_base(monkeypatch, private_key) -> None:
    monkeypatch.setenv("APPLE_TEAM_ID", TEAM_ID)
    monkeypatch.setenv("APPLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("APPLE_KEY_ID", KEY_ID)
    monkeypatch.setenv("APPLE_REDIRECT_URI", REDIRECT_URI)
    monkeypatch.setenv("APPLE_ISSUER", ISSUER)
    monkeypatch.setenv("APPLE_AUTH_URL", f"{ISSUER}/auth/authorize")
    monkeypatch.setenv("APPLE_TOKEN_URL", f"{ISSUER}/auth/token")
    monkeypatch.setenv("APPLE_JWKS_JSON", json.dumps({"keys": [_jwk(private_key.public_key())]}))
    monkeypatch.setenv("FRONTEND_URL", "https://otdzen.app")
    monkeypatch.setenv("AUTH_ALLOWED_ORIGINS", "https://otdzen.app,https://www.otdzen.app")
    monkeypatch.setenv("OTDZEN_BUYER_SESSION_SECRET", "buyer-session-test-secret")
    monkeypatch.delenv("SESSION_COOKIE_DOMAIN", raising=False)
    reset_apple_auth_caches()
    reset_rate_limit_store()


def _configure_apple(monkeypatch, private_key) -> None:
    _configure_apple_base(monkeypatch, private_key)
    monkeypatch.setenv("APPLE_PRIVATE_KEY", _apple_private_key_pem())
    monkeypatch.delenv("APPLE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.delenv("APPLE_PRIVATE_KEY_BASE64", raising=False)


def _id_claims(
    *,
    subject: str = "apple-subject-1",
    nonce: str,
    email: str = "buyer@example.com",
    email_verified: bool | str = True,
    is_private_email: bool | str = False,
) -> dict[str, object]:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "sub": subject,
        "aud": CLIENT_ID,
        "exp": now + 600,
        "iat": now,
        "nonce": nonce,
        "email": email,
        "email_verified": email_verified,
        "is_private_email": is_private_email,
    }


def _start_apple(client: TestClient) -> tuple[str, str]:
    response = client.get("/api/auth/apple/start", follow_redirects=False)
    assert response.status_code == 307

    location = response.headers["location"]
    assert "response_type=code%20id_token" in location
    assert "scope=name%20email" in location
    assert "code+id_token" not in location
    assert "name+email" not in location
    parsed = urlparse(location)
    params = parse_qs(parsed.query)
    assert parsed.geturl().startswith(f"{ISSUER}/auth/authorize?")
    assert params["client_id"] == [CLIENT_ID]
    assert params["redirect_uri"] == [REDIRECT_URI]
    assert params["scope"] == ["name email"]
    assert params["response_type"] == ["code id_token"]
    assert params["response_mode"] == ["form_post"]
    return params["state"][0], params["nonce"][0]


def _assert_apple_failure_redirect(response, reason: str) -> None:
    assert response.status_code == 303
    assert response.headers["location"] == f"https://otdzen.app/auth?error=invalid&provider=apple&reason={reason}"
    set_cookie = response.headers["set-cookie"].lower()
    assert APPLE_OAUTH_COOKIE in set_cookie
    assert "max-age=0" in set_cookie


def _patch_token_response(monkeypatch, id_token: str) -> dict[str, str]:
    captured_form: dict[str, str] = {}

    def fake_post_form_json(_url: str, form: dict[str, str]) -> dict[str, str]:
        captured_form.update(form)
        return {"token_type": "Bearer", "id_token": id_token}

    monkeypatch.setattr("services.api.apple_auth._post_form_json", fake_post_form_json)
    return captured_form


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


def test_apple_start_builds_form_post_authorization_request(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            state, nonce = _start_apple(_client())
            assert state
            assert nonce

            async with session_factory() as session:
                audit = (await session.execute(select(AuditEvent))).scalar_one()
                assert audit.event_type == "auth.apple.start"
                assert audit.payload_json["scope"] == "name email"
                assert audit.payload_json["response_mode"] == "form_post"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_start_state_cookie_supports_form_post_callback(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            response = _client().get("/api/auth/apple/start", follow_redirects=False)

            set_cookie = response.headers["set-cookie"].lower()
            assert APPLE_OAUTH_COOKIE in set_cookie
            assert "httponly" in set_cookie
            assert "secure" in set_cookie
            assert "samesite=none" in set_cookie
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_client_secret_accepts_render_secret_file_path(monkeypatch, tmp_path):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _configure_apple_base(monkeypatch, private_key)
    pem = _apple_private_key_pem()
    secret_file = tmp_path / "AuthKey_ABC123DEFG.p8"
    secret_file.write_text(pem, encoding="utf-8")
    monkeypatch.setenv("APPLE_PRIVATE_KEY", str(secret_file))
    monkeypatch.delenv("APPLE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.delenv("APPLE_PRIVATE_KEY_BASE64", raising=False)

    client_secret = build_apple_client_secret()

    assert client_secret.count(".") == 2


def test_apple_client_secret_accepts_base64_private_key(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _configure_apple_base(monkeypatch, private_key)
    pem = _apple_private_key_pem()
    monkeypatch.delenv("APPLE_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("APPLE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.setenv("APPLE_PRIVATE_KEY_BASE64", base64.b64encode(pem.encode("utf-8")).decode("ascii"))

    client_secret = build_apple_client_secret()

    assert client_secret.count(".") == 2


def test_apple_client_secret_accepts_env_assignment_with_single_quotes(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _configure_apple_base(monkeypatch, private_key)
    pem = _apple_private_key_pem().replace("\n", "\\n")
    monkeypatch.setenv("APPLE_PRIVATE_KEY", f"APPLE_PRIVATE_KEY='{pem}'")
    monkeypatch.delenv("APPLE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.delenv("APPLE_PRIVATE_KEY_BASE64", raising=False)

    client_secret = build_apple_client_secret()

    assert client_secret.count(".") == 2


def test_apple_client_secret_accepts_collapsed_one_line_pem(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _configure_apple_base(monkeypatch, private_key)
    pem = _apple_private_key_pem()
    collapsed = "".join(pem.splitlines())
    monkeypatch.setenv("APPLE_PRIVATE_KEY", collapsed)
    monkeypatch.delenv("APPLE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.delenv("APPLE_PRIVATE_KEY_BASE64", raising=False)

    client_secret = build_apple_client_secret()

    assert client_secret.count(".") == 2


def test_apple_callback_rejects_missing_state(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            response = _client().post(
                "/api/auth/apple/callback",
                data={"code": "provider-code"},
                follow_redirects=False,
            )

            _assert_apple_failure_redirect(response, "missing_callback")
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_callback_rejects_state_mismatch(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            client = _client()
            _start_apple(client)
            response = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": "wrong-state"},
                follow_redirects=False,
            )

            _assert_apple_failure_redirect(response, "invalid_state")
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_callback_rejects_token_exchange_failure_without_500(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            client = _client()
            state, _nonce = _start_apple(client)

            def fake_post_form_json(_url: str, _form: dict[str, str]) -> dict[str, str]:
                raise HTTPError(
                    _url,
                    400,
                    "Bad Request",
                    hdrs=None,
                    fp=BytesIO(b'{"error":"invalid_client","error_description":"client secret is invalid"}'),
                )

            monkeypatch.setattr("services.api.apple_auth._post_form_json", fake_post_form_json)

            response = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": state},
                follow_redirects=False,
            )

            _assert_apple_failure_redirect(response, "token_exchange")

            async with session_factory() as session:
                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()
                assert [event.event_type for event in audits] == [
                    "auth.apple.start",
                    "auth.apple.callback.failure",
                ]
                assert audits[-1].payload_json["reason"] == "token_exchange"
                assert "invalid_client" in audits[-1].payload_json["detail"]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"iss": "https://issuer.example.com"}, "invalid_issuer"),
        ({"aud": "wrong-client"}, "invalid_audience"),
        ({"exp": 1}, "expired_token"),
        ({"nonce": "wrong-nonce"}, "invalid_nonce"),
    ],
)
def test_apple_callback_rejects_invalid_id_token_claims(monkeypatch, overrides, reason):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            client = _client()
            state, nonce = _start_apple(client)
            claims = {**_id_claims(nonce=nonce), **overrides}
            _patch_token_response(monkeypatch, _jwt(private_key, claims))

            response = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": state},
                follow_redirects=False,
            )

            _assert_apple_failure_redirect(response, reason)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_login_creates_new_buyer_and_me_session(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            client = _client()
            state, nonce = _start_apple(client)
            token = _jwt(private_key, _id_claims(subject="new-apple-subject", nonce=nonce))
            captured_form = _patch_token_response(monkeypatch, token)

            response = client.post(
                "/api/auth/apple/callback",
                data={
                    "code": "provider-code",
                    "state": state,
                    "user": json.dumps({"name": {"firstName": "Apple", "lastName": "Buyer"}}),
                },
                follow_redirects=False,
            )

            assert response.status_code == 303
            assert response.headers["location"] == "https://otdzen.app/intake"
            assert BUYER_SESSION_COOKIE in response.headers["set-cookie"]
            assert captured_form["grant_type"] == "authorization_code"
            assert captured_form["client_id"] == CLIENT_ID
            assert captured_form["client_secret"].count(".") == 2

            me = client.get("/api/auth/me")
            assert me.status_code == 200
            assert me.json()["email"] == "buyer@example.com"
            assert me.json()["legal_name"] == "Apple Buyer"

            async with session_factory() as session:
                buyer = (await session.execute(select(Buyer))).scalar_one()
                identity = (await session.execute(select(AuthIdentity))).scalar_one()
                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()

                assert buyer.email == "buyer@example.com"
                assert buyer.password_hash is None
                assert identity.buyer_id == buyer.id
                assert identity.provider == "apple"
                assert identity.subject == "new-apple-subject"
                assert identity.provider_subject == "new-apple-subject"
                assert identity.email_verified is True
                assert identity.name == "Apple Buyer"
                assert identity.raw_profile_json == {
                    "provider": "apple",
                    "issuer": ISSUER,
                    "subject": "new-apple-subject",
                    "email": "buyer@example.com",
                    "email_verified": True,
                    "is_private_email": False,
                    "name": "Apple Buyer",
                }
                assert [event.event_type for event in audits] == [
                    "auth.apple.start",
                    "auth.apple.callback.success",
                    "auth.buyer.created",
                    "auth.login",
                ]
                assert audits[-1].payload_json["created_buyer"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_login_returns_existing_buyer_by_provider_subject(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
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
                    provider="apple",
                    issuer=ISSUER,
                    subject="apple-subject-1",
                    provider_subject="apple-subject-1",
                    email="buyer@example.com",
                    email_verified=True,
                    name="Existing Buyer",
                )
                session.add_all([buyer, identity])
                await session.commit()

            client = _client()
            state, nonce = _start_apple(client)
            token = _jwt(private_key, _id_claims(subject="apple-subject-1", nonce=nonce))
            _patch_token_response(monkeypatch, token)

            response = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": state},
                follow_redirects=False,
            )

            assert response.status_code == 303
            assert response.headers["location"] == "https://otdzen.app/dashboard"
            me = client.get("/api/auth/me")
            assert me.status_code == 200
            assert me.json()["id"] == 42

            async with session_factory() as session:
                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()
                stored_buyer = await session.get(Buyer, 42)
                assert stored_buyer is not None
                assert stored_buyer.legal_name == "Existing Buyer"
                assert [event.event_type for event in audits] == [
                    "auth.apple.start",
                    "auth.apple.callback.success",
                    "auth.login",
                ]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_login_links_verified_existing_buyer(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=7,
                        email="buyer@example.com",
                        legal_name="Existing Buyer",
                        home_state="TX",
                        active=True,
                        subscription_tier="free",
                    )
                )
                await session.commit()

            client = _client()
            state, nonce = _start_apple(client)
            token = _jwt(private_key, _id_claims(subject="linked-apple-subject", nonce=nonce))
            _patch_token_response(monkeypatch, token)

            response = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": state},
                follow_redirects=False,
            )

            assert response.status_code == 303
            assert response.headers["location"] == "https://otdzen.app/dashboard"
            async with session_factory() as session:
                identity = (await session.execute(select(AuthIdentity))).scalar_one()
                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()
                assert identity.buyer_id == 7
                assert identity.provider == "apple"
                assert identity.provider_subject == "linked-apple-subject"
                assert [event.event_type for event in audits] == [
                    "auth.apple.start",
                    "auth.apple.callback.success",
                    "auth.identity.linked",
                    "auth.login",
                ]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_private_relay_email_does_not_merge_existing_buyer(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, session_factory = await _setup_db()
        try:
            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=8,
                        email="relay@privaterelay.appleid.com",
                        legal_name="Existing Buyer",
                        home_state="TX",
                        active=True,
                        subscription_tier="free",
                    )
                )
                await session.commit()

            client = _client()
            state, nonce = _start_apple(client)
            token = _jwt(
                private_key,
                _id_claims(
                    subject="relay-apple-subject",
                    nonce=nonce,
                    email="relay@privaterelay.appleid.com",
                    email_verified=True,
                    is_private_email=True,
                ),
            )
            _patch_token_response(monkeypatch, token)

            response = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": state},
                follow_redirects=False,
            )

            _assert_apple_failure_redirect(response, "private_relay")
            async with session_factory() as session:
                identities = (await session.execute(select(AuthIdentity))).scalars().all()
                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()
                assert identities == []
                assert audits[-1].event_type == "auth.apple.callback.failure"
                assert audits[-1].payload_json["reason"] == "private_relay"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_apple_logout_clears_session_cookie(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_apple(monkeypatch, private_key)
        engine, _session_factory = await _setup_db()
        try:
            client = _client()
            state, nonce = _start_apple(client)
            token = _jwt(private_key, _id_claims(subject="logout-apple-subject", nonce=nonce))
            _patch_token_response(monkeypatch, token)
            login = client.post(
                "/api/auth/apple/callback",
                data={"code": "provider-code", "state": state},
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
