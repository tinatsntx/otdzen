from fastapi.testclient import TestClient

from packages.db.database import get_db
from services.api.main import app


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


def test_health_remains_public(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")

    client = _client()
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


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

        assert response.status_code == 200
        assert response.json() == []
    finally:
        app.dependency_overrides.clear()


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
