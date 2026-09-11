"""Operator HMAC token enforcement and real health probe coverage.

When ``OTDZEN_OPERATOR_SESSION_SECRET`` is configured, operator-header
assertions must carry a valid Next-minted signed token; internal-key callers
with bare operator headers must be rejected on admin routes.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base, get_db
from services.api.main import app

SESSION_SECRET = "test-operator-session-secret"


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def mint_operator_token(
    *,
    email: str = "admin@otdzen.app",
    role: str = "admin",
    session_version: int = 0,
    exp_offset: int = 3600,
    secret: str = SESSION_SECRET,
) -> str:
    claims = {
        "email": email,
        "name": "Admin",
        "role": role,
        "sessionVersion": session_version,
        "iat": int(time.time()),
        "exp": int(time.time()) + exp_offset,
    }
    payload_b64 = _b64url(json.dumps(claims).encode())
    signature = _b64url(
        hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
    )
    return f"{payload_b64}.{signature}"


def _operator_headers(token: str | None) -> dict[str, str]:
    headers = {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "admin@otdzen.app",
        "x-otdzen-operator-name": "Admin",
        "x-otdzen-operator-role": "admin",
    }
    if token:
        headers["x-otdzen-operator-token"] = token
    return headers


@pytest.fixture
def operator_secret(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.setenv("OTDZEN_OPERATOR_SESSION_SECRET", SESSION_SECRET)


def test_internal_key_with_operator_headers_but_no_token_is_403(operator_secret):
    client = _client()
    response = client.post(
        "/api/admin/voice/calls",
        headers=_operator_headers(None),
        json={"request_id": 1},
    )
    assert response.status_code == 403


def test_internal_key_without_token_denied_on_operator_registry(operator_secret):
    response = _client().get(
        "/api/admin/autopilot-execution-providers",
        headers=_operator_headers(None),
    )
    assert response.status_code == 403


def test_invalid_operator_token_signature_is_403(operator_secret):
    response = _client().get(
        "/api/admin/autopilot-execution-providers",
        headers=_operator_headers(
            mint_operator_token(secret="wrong-secret")
        ),
    )
    assert response.status_code == 403


def test_expired_operator_token_is_403(operator_secret):
    response = _client().get(
        "/api/admin/autopilot-execution-providers",
        headers=_operator_headers(mint_operator_token(exp_offset=-60)),
    )
    assert response.status_code == 403


def test_header_token_identity_mismatch_is_403(operator_secret):
    headers = _operator_headers(mint_operator_token(email="other@otdzen.app"))
    response = _client().get(
        "/api/admin/autopilot-execution-providers",
        headers=headers,
    )
    assert response.status_code == 403


def test_valid_operator_token_passes_identity_middleware(operator_secret):
    # Legacy (sessionVersion 0) tokens skip the DB session check; the
    # endpoint itself may still 4xx/5xx but must not be an auth 403.
    response = _client().get(
        "/api/admin/autopilot-execution-providers",
        headers=_operator_headers(mint_operator_token()),
    )
    assert response.status_code != 403


def test_health_probe_reports_database_revision_and_sha(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123")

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
                await conn.execute(
                    __import__("sqlalchemy").text(
                        "CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32))"
                    )
                )
                await conn.execute(
                    __import__("sqlalchemy").text(
                        "INSERT INTO alembic_version (version_num) VALUES ('testrev123')"
                    )
                )
            app.dependency_overrides[get_db] = override_db
            response = _client().get("/health")
            assert response.status_code == 200
            payload = response.json()
            assert payload["status"] == "ok"
            assert payload["database"] == "ok"
            assert payload["alembic_revision"] == "testrev123"
            assert payload["git_sha"] == "abc123"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_health_probe_returns_503_when_database_unreachable(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        class FailingSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def execute(self, *args, **kwargs):
                raise RuntimeError("db down")

        async def override_db():
            yield FailingSession()

        try:
            app.dependency_overrides[get_db] = override_db
            response = _client().get("/health")
            assert response.status_code == 503
            assert response.json()["status"] == "unavailable"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
