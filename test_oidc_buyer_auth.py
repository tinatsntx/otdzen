import asyncio
import base64
import json
import time
from urllib.parse import parse_qs, urlparse

from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives import hashes
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, AuthIdentity, Buyer, Quote, VehicleRequest
from services.api.main import app
from services.api.oidc import reset_oidc_caches


ISSUER = "https://issuer.example.com"
AUDIENCE = "otdzen-api"
CLIENT_ID = "otdzen-web"
KID = "test-key"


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


def _jwt(private_key, claims: dict[str, object], *, header_type: str = "JWT") -> str:
    header = {"alg": "RS256", "kid": KID, "typ": header_type}
    encoded_header = _b64(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_claims = _b64(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{encoded_header}.{encoded_claims}.{_b64(signature)}"


def _configure_oidc(monkeypatch, private_key) -> None:
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.setenv("OTDZEN_OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("OTDZEN_OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("OTDZEN_OIDC_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("OTDZEN_OIDC_AUTHORIZATION_ENDPOINT", f"{ISSUER}/authorize")
    monkeypatch.setenv("OTDZEN_OIDC_TOKEN_ENDPOINT", f"{ISSUER}/token")
    monkeypatch.setenv("OTDZEN_OIDC_JWKS_JSON", json.dumps({"keys": [_jwk(private_key.public_key())]}))
    reset_oidc_caches()


def _access_claims(subject: str = "oidc-subject-1") -> dict[str, object]:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "sub": subject,
        "aud": AUDIENCE,
        "exp": now + 600,
        "iat": now,
        "token_use": "access",
        "scope": "openid profile email",
    }


def _id_claims(subject: str = "oidc-subject-1", *, nonce: str = "nonce-value-for-oidc-test") -> dict[str, object]:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "sub": subject,
        "aud": AUDIENCE,
        "exp": now + 600,
        "iat": now,
        "token_use": "id",
        "nonce": nonce,
        "email": "buyer@example.com",
        "email_verified": True,
        "name": "OIDC Buyer",
    }


def test_oidc_authorize_url_uses_pkce_challenge(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _configure_oidc(monkeypatch, private_key)

    response = _client().post(
        "/api/auth/oidc/authorize-url",
        headers={"x-otdzen-internal-key": "topsecret"},
        json={
            "redirect_uri": "https://otdzen.app/api/buyer-session/oidc/callback",
            "code_challenge": "a" * 43,
            "state": "state-value-for-oidc-test",
            "nonce": "nonce-value-for-oidc-test",
        },
    )

    assert response.status_code == 200
    parsed = urlparse(response.json()["authorization_url"])
    params = parse_qs(parsed.query)
    assert parsed.geturl().startswith(f"{ISSUER}/authorize?")
    assert params["response_type"] == ["code"]
    assert params["client_id"] == [CLIENT_ID]
    assert params["code_challenge"] == ["a" * 43]
    assert params["code_challenge_method"] == ["S256"]


def test_oidc_bearer_token_maps_subject_to_internal_buyer(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_oidc(monkeypatch, private_key)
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
                    legal_name="Linked Buyer",
                    home_state="TX",
                    active=True,
                    subscription_tier="free",
                )
                identity = AuthIdentity(
                    buyer_id=1,
                    provider="oidc",
                    issuer=ISSUER,
                    subject="oidc-subject-1",
                    provider_subject="oidc-subject-1",
                    email="buyer@example.com",
                    email_verified=True,
                )
                session.add_all([buyer, identity])
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            token = _jwt(private_key, _access_claims())
            response = _client().get("/api/auth/me", headers={"authorization": f"Bearer {token}"})

            assert response.status_code == 200
            assert response.json()["id"] == 1
            assert response.json()["email"] == "buyer@example.com"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_oidc_bearer_rejects_id_token_for_api_calls(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _configure_oidc(monkeypatch, private_key)

    token = _jwt(private_key, _id_claims())
    response = _client().get("/api/auth/me", headers={"authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid OIDC access token"


def test_oidc_code_exchange_links_existing_buyer_without_claim_policy_state(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_oidc(monkeypatch, private_key)
        captured_form: dict[str, str] = {}
        id_claims = {
            **_id_claims(),
            "approval_state": "approved",
            "policy_status": "allow",
            "consent": {"sms": True},
        }
        id_token = _jwt(private_key, id_claims)
        access_token = _jwt(private_key, _access_claims())

        def fake_post_form_json(_url: str, form: dict[str, str]) -> dict[str, str]:
            captured_form.update(form)
            return {"token_type": "Bearer", "id_token": id_token, "access_token": access_token}

        monkeypatch.setattr("services.api.oidc._post_form_json", fake_post_form_json)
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
                        legal_name="Existing Buyer",
                        home_state="TX",
                        active=True,
                        subscription_tier="free",
                        sms_opt_in=False,
                        approvals_json={},
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            response = _client().post(
                "/api/auth/oidc/callback",
                headers={"x-otdzen-internal-key": "topsecret"},
                json={
                    "code": "authorization-code-from-provider",
                    "redirect_uri": "https://otdzen.app/api/buyer-session/oidc/callback",
                    "code_verifier": "v" * 43,
                    "nonce": "nonce-value-for-oidc-test",
                },
            )

            assert response.status_code == 200
            assert response.json()["id"] == 1
            assert response.json()["auth_provider"] == "oidc"
            assert captured_form["grant_type"] == "authorization_code"
            assert captured_form["code_verifier"] == "v" * 43

            async with session_factory() as session:
                identity = (
                    await session.execute(
                        select(AuthIdentity).where(
                            AuthIdentity.issuer == ISSUER,
                            AuthIdentity.subject == "oidc-subject-1",
                        )
                    )
                ).scalar_one()
                stored_buyer = await session.get(Buyer, 1)

                assert identity.buyer_id == 1
                assert identity.email == "buyer@example.com"
                assert identity.email_verified is True
                assert stored_buyer is not None
                assert stored_buyer.sms_opt_in is False
                assert stored_buyer.approvals_json == {}
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_oidc_bearer_identity_wins_over_spoofed_buyer_headers(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_oidc(monkeypatch, private_key)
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
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="OIDC Buyer", home_state="TX", active=True),
                        Buyer(id=2, email="spoof@example.com", legal_name="Spoof Buyer", home_state="TX", active=True),
                        AuthIdentity(
                            buyer_id=1,
                            provider="oidc",
                            issuer=ISSUER,
                            subject="oidc-subject-1",
                            provider_subject="oidc-subject-1",
                            email="buyer@example.com",
                            email_verified=True,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            token = _jwt(private_key, _access_claims())
            response = _client().get(
                "/api/auth/me",
                headers={
                    "authorization": f"Bearer {token}",
                    "x-otdzen-buyer-id": "2",
                    "x-otdzen-buyer-email": "spoof@example.com",
                },
            )

            assert response.status_code == 200
            assert response.json()["id"] == 1
            assert response.json()["email"] == "buyer@example.com"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_oidc_claims_do_not_populate_vehicle_request_quote_policy_or_approval_state(monkeypatch):
    async def scenario():
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _configure_oidc(monkeypatch, private_key)
        malicious_claims = {
            **_access_claims(),
            "email": "buyer@example.com",
            "approval_state": "approved",
            "policy_status": "allow",
            "consent": {"sms": True},
            "buyer_id": 2,
            "target_otd": 1,
            "quote": {"total_otd": 1},
            "vehicle_request_status": "completed",
        }
        token = _jwt(private_key, malicious_claims)
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="OIDC Buyer", home_state="TX", active=True),
                        Buyer(id=2, email="spoof@example.com", legal_name="Spoof Buyer", home_state="TX", active=True),
                        AuthIdentity(
                            buyer_id=1,
                            provider="oidc",
                            issuer=ISSUER,
                            subject="oidc-subject-1",
                            provider_subject="oidc-subject-1",
                            email="buyer@example.com",
                            email_verified=True,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            monkeypatch.setattr("services.api.main.vehicle_catalog_service.is_supported_model", supported_model)
            response = _client().post(
                "/api/vehicle-requests",
                headers={
                    "authorization": f"Bearer {token}",
                    "x-otdzen-buyer-id": "2",
                    "x-otdzen-buyer-email": "spoof@example.com",
                },
                json={
                    "buyer_id": 2,
                    "purchase_state": "TX",
                    "search_city": "Austin",
                    "year_range": "2026",
                    "make": "Toyota",
                    "model": "RAV4",
                    "trim": "XLE",
                    "drivetrain": "AWD",
                    "msrp_cap": 43000,
                    "target_otd": 41000,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                    "sms_opt_in": False,
                    "notes": "state should come only from request body and OTDZEN tables",
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["buyer_id"] == 1
            assert payload["target_otd"] == 41000
            assert payload["status"] != "completed"

            async with session_factory() as session:
                stored_request = await session.get(VehicleRequest, payload["id"])
                stored_buyer = await session.get(Buyer, 1)
                approvals = (await session.execute(select(ApprovalGate))).scalars().all()
                quotes = (await session.execute(select(Quote))).scalars().all()

                assert stored_request is not None
                assert stored_request.buyer_id == 1
                assert stored_request.target_otd == 41000
                assert stored_request.sms_opt_in is False
                assert stored_buyer is not None
                assert stored_buyer.sms_opt_in is False
                assert stored_buyer.approvals_json in ({}, None)
                assert approvals == []
                assert quotes == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
