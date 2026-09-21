"""Pilot report ingest uses hermetic issue tracker transports, never live APIs."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
from threading import Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import Buyer, UserReport
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.api import user_report_delivery
from services.api import user_reports
from services.api.user_reports import MAX_BODY_BYTES, MAX_REPORTS_PER_HOUR, MAX_SCREENSHOT_BYTES

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")


def payload(**changes):
    return {
        "route": "/app/requests/42", "appVersion": "dev-test.17", "platform": "web",
        "note": "The quote table is clipped", "screenshot": {"contentType": "image/png", "base64": base64.b64encode(PNG).decode()},
        **changes,
    }


@pytest.fixture
def reports(tmp_path, monkeypatch):
    for key, value in {
        "OTDZEN_USER_REPORTS_ENABLED": "true", "OTDZEN_APP_URL": "https://otdzen.example",
        "OTDZEN_WRITE_RATE_LIMIT": "10000", "OTDZEN_READ_RATE_LIMIT": "10000",
        "LINEAR_API_KEY": "test-linear-secret", "LINEAR_TEAM_ID": "dev-team-uuid",
        "LINEAR_PROJECT_ID": "otdzen-project-uuid", "LINEAR_USER_REPORT_LABEL_ID": "user-report-label-uuid",
        "GITHUB_USER_REPORT_TOKEN": "test-github-secret", "GITHUB_USER_REPORT_REPOSITORY": "test/private-reports",
    }.items():
        monkeypatch.setenv(key, value)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'reports.db'}")

    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def prepare():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with factory() as session:
            session.add_all([Buyer(id=1, email="one@example.test"), Buyer(id=2, email="two@example.test")])
            await session.commit()

    async def override_db():
        async with factory() as session:
            yield session

    asyncio.run(prepare())
    calls = []
    reply = {"status": 200, "body": {"data": {"issueCreate": {"success": True, "issue": {"id": "created-linear-issue"}}}}}

    def transport(request):
        calls.append(request)
        if reply.get("timeout"):
            raise httpx.ReadTimeout("do-not-leak-provider-secret", request=request)
        return httpx.Response(reply["status"], json=reply["body"])

    original_client = httpx.AsyncClient
    monkeypatch.setattr(user_report_delivery.httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(transport), **kwargs))
    app.dependency_overrides[get_db] = override_db
    reset_rate_limit_store()
    with TestClient(app, base_url="http://localhost", headers={
        "x-otdzen-internal-key": "isolated-test-key", "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "one@example.test", "x-otdzen-buyer-session-version": "1",
    }) as client:
        yield client, calls, reply, factory
    app.dependency_overrides.pop(get_db, None)
    reset_rate_limit_store()
    asyncio.run(engine.dispose())


def submit(client, body=None, key=None, **kwargs):
    return client.post("/api/user-reports", json=payload() if body is None else body,
                       headers={"Idempotency-Key": key or str(uuid4()), **kwargs})


def stored(factory):
    async def run():
        async with factory() as session:
            return (await session.execute(select(UserReport))).scalars().all()
    return asyncio.run(run())


def allow_retry(factory):
    async def run():
        async with factory() as session:
            report = (await session.execute(select(UserReport))).scalar_one()
            report.attempted_at = utc_now() - timedelta(minutes=1)
            await session.commit()
    asyncio.run(run())


def test_linear_receives_medium_priority_label_and_evidence_and_replay_is_durable(reports, monkeypatch):
    client, calls, _, factory = reports
    key = str(uuid4())
    response = submit(client, key=key)
    assert response.status_code == 201
    report_id = response.json()["reportId"]
    sent = json.loads(calls[0].content)["variables"]["input"]
    assert sent["priority"] == 3
    assert sent["teamId"] == "dev-team-uuid"
    assert sent["projectId"] == "otdzen-project-uuid"
    assert sent["labelIds"] == ["user-report-label-uuid"]
    assert sent["title"] == payload()["note"]
    for value in (payload()["route"], payload()["appVersion"], '"platform": "web"', f"/api/user-reports/{report_id}/screenshot"):
        assert value in sent["description"]
    assert "test-linear-secret" not in response.text + sent["description"]
    assert calls[0].headers["authorization"] == "test-linear-secret"
    assert stored(factory)[0].screenshot_bytes == PNG
    # A fresh request/session replays even with tracker settings now unavailable.
    monkeypatch.delenv("LINEAR_API_KEY")
    monkeypatch.delenv("GITHUB_USER_REPORT_TOKEN")
    replay = submit(client, key=key)
    assert replay.status_code == 200
    assert replay.json() == response.json()
    assert len(calls) == 1
    assert submit(client, payload(note="Changed"), key).status_code == 409


@pytest.mark.parametrize("field,value", [
    ("route", None), ("route", ""), ("route", " "), ("route", "https://evil.example/a"),
    ("route", "/app?token=private"), ("route", "/app#private"), ("route", "//example.com"),
    ("appVersion", None), ("appVersion", ""), ("appVersion", " "),
    ("platform", "unknown"), ("note", "x" * 1001), ("priority", 1),
])
def test_missing_or_invalid_metadata_fails_closed(reports, field, value):
    client, calls, _, factory = reports
    body = payload(**{field: value})
    if value is None:
        body.pop(field)
    response = submit(client, body)
    assert response.status_code == 422
    assert not calls and not stored(factory)


@pytest.mark.parametrize("screenshot", [None, {"contentType": "image/png", "base64": "not-base64"},
    {"contentType": "image/png", "base64": base64.b64encode(b"<script>secret</script>").decode()},
    {"contentType": "image/svg+xml", "base64": base64.b64encode(PNG).decode()}])
def test_screenshot_is_required_and_type_checked(reports, screenshot):
    client, calls, _, _ = reports
    response = submit(client, payload(screenshot=screenshot))
    assert response.status_code == 422
    assert "<script>" not in response.text and PNG.hex() not in response.text
    assert not calls


def test_payload_and_screenshot_size_limits(reports):
    client, calls, _, _ = reports
    response = client.post("/api/user-reports", content=b"x" * (MAX_BODY_BYTES + 1), headers={
        "Content-Type": "application/json", "Idempotency-Key": str(uuid4()),
    })
    assert response.status_code == 413
    body = payload(screenshot={"contentType": "image/png", "base64": base64.b64encode(b"x" * (MAX_SCREENSHOT_BYTES + 1)).decode()})
    assert submit(client, body).status_code in {413, 422}
    assert not calls


def test_gate_auth_origin_and_key_are_required(reports, monkeypatch):
    client, calls, _, _ = reports
    monkeypatch.setenv("OTDZEN_USER_REPORTS_ENABLED", "false")
    assert submit(client).status_code == 404
    monkeypatch.setenv("OTDZEN_USER_REPORTS_ENABLED", "true")
    assert submit(client, **{"x-otdzen-buyer-id": "", "x-otdzen-buyer-email": ""}).status_code == 401
    assert submit(client, **{"x-otdzen-internal-key": "wrong"}).status_code == 403
    assert submit(client, **{"x-otdzen-buyer-session-version": "99"}).status_code == 401
    assert submit(client, origin="https://evil.example").status_code == 403
    assert submit(client, **{"sec-fetch-site": "cross-site"}).status_code == 403
    assert client.post("/api/user-reports", json=payload()).status_code == 422
    assert submit(client, key="not-a-uuid").status_code == 422
    assert not calls


def test_github_fallback_only_when_linear_unset_and_logs_no_content(reports, monkeypatch, caplog):
    client, calls, reply, _ = reports
    monkeypatch.delenv("LINEAR_API_KEY")
    reply.update(status=201, body={"number": 17})
    with caplog.at_level("INFO", logger="otdzen.user_reports"):
        response = submit(client, payload(note=""))
    assert response.status_code == 201
    assert str(calls[0].url) == "https://api.github.com/repos/test/private-reports/issues"
    issue = json.loads(calls[0].content)
    assert issue["title"] == "User report: /app/requests/42"
    assert issue["labels"] == ["user-report"]
    assert "Priority: Medium" in issue["body"]
    assert "user_report_github_fallback" in caplog.text
    assert "test-github-secret" not in caplog.text
    assert "/app/requests/42" not in caplog.text
    assert base64.b64encode(PNG).decode() not in caplog.text


def test_title_truncation_and_optional_note(reports):
    client, calls, _, _ = reports
    assert submit(client, payload(note="word " * 100)).status_code == 201
    assert len(json.loads(calls[0].content)["variables"]["input"]["title"]) == 120
    body = payload()
    del body["note"]
    assert submit(client, body).status_code == 201
    assert json.loads(calls[1].content)["variables"]["input"]["title"] == "User report: /app/requests/42"


def test_partial_linear_configuration_does_not_fall_back(reports, monkeypatch):
    client, calls, _, factory = reports
    monkeypatch.delenv("LINEAR_PROJECT_ID")
    assert submit(client).status_code == 503
    assert not calls and not stored(factory)


def test_no_provider_fails_without_claiming_success(reports, monkeypatch):
    client, calls, _, factory = reports
    monkeypatch.delenv("LINEAR_API_KEY")
    monkeypatch.delenv("GITHUB_USER_REPORT_TOKEN")
    assert submit(client).status_code == 503
    assert not calls and not stored(factory)


@pytest.mark.parametrize("provider", ["linear", "github"])
def test_known_provider_rejection_can_retry_same_report_with_cooldown(reports, monkeypatch, provider):
    client, calls, reply, factory = reports
    if provider == "github":
        monkeypatch.delenv("LINEAR_API_KEY")
    key = str(uuid4())
    reply.update(status=429, body={"message": "private-provider-details"})
    response = submit(client, key=key)
    assert response.status_code == 503 and "private-provider-details" not in response.text
    assert submit(client, key=key).status_code == 429
    assert len(calls) == 1
    allow_retry(factory)
    reply.update(status=201 if provider == "github" else 200, body={"number": 18} if provider == "github" else {"data": {"issueCreate": {"success": True, "issue": {"id": "recovered"}}}})
    assert submit(client, key=key).status_code == 201
    assert len(stored(factory)) == 1
    assert stored(factory)[0].attempt_count == 2
    assert len(calls) == 2


@pytest.mark.parametrize("failure", ["timeout", "server_error", "graphql_error", "malformed"])
def test_ambiguous_delivery_is_not_resent_or_fallen_back(reports, failure):
    client, calls, reply, factory = reports
    if failure == "timeout":
        reply["timeout"] = True
    elif failure == "server_error":
        reply.update(status=500, body={"message": "private-provider-details"})
    elif failure == "graphql_error":
        reply["body"] = {"errors": [{"message": "private-provider-details"}]}
    else:
        reply["body"] = {"data": []}
    key = str(uuid4())
    response = submit(client, key=key)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "delivery_pending"
    assert "private-provider-details" not in response.text
    allow_retry(factory)
    assert submit(client, key=key).status_code == 503
    assert len(calls) == 1 and stored(factory)[0].status == "unknown"


def test_rate_limit_is_buyer_scoped_and_replays_do_not_consume_it(reports):
    client, calls, _, factory = reports
    key = str(uuid4())
    assert submit(client, key=key).status_code == 201
    for _ in range(MAX_REPORTS_PER_HOUR - 1):
        assert submit(client).status_code == 201
    response = submit(client)
    assert response.status_code == 429 and response.headers["retry-after"] == "3600"
    assert submit(client, key=key).status_code == 200
    assert submit(client, key=key, **{"x-otdzen-buyer-id": "2", "x-otdzen-buyer-email": "two@example.test"}).status_code == 201
    assert len(calls) == len(stored(factory)) == MAX_REPORTS_PER_HOUR + 1


def test_in_flight_retry_cannot_start_another_issue(reports, monkeypatch):
    client, calls, _, factory = reports
    started, release = Event(), Event()
    original = user_reports.create_issue

    async def held_delivery(report, config):
        started.set()
        await asyncio.to_thread(release.wait, 5)
        return await original(report, config)

    monkeypatch.setattr(user_reports, "create_issue", held_delivery)
    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(submit, client, None, key)
        try:
            assert started.wait(5)
            response = submit(client, key=key)
            assert response.status_code == 503
            assert response.json()["detail"]["code"] == "delivery_pending"
            assert not calls
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 201
    assert len(calls) == len(stored(factory)) == 1


def test_retry_attempts_are_bounded(reports):
    client, calls, reply, factory = reports
    reply.update(status=403, body={"error": "rejected"})
    key = str(uuid4())
    for _ in range(3):
        assert submit(client, key=key).status_code == 503
        allow_retry(factory)
    exhausted = submit(client, key=key)
    assert exhausted.status_code == 409
    assert exhausted.json()["detail"]["code"] == "delivery_failed"
    assert len(calls) == 3 and stored(factory)[0].attempt_count == 3


def test_database_failure_does_not_expose_evidence_or_resend(reports, monkeypatch):
    from sqlalchemy.exc import OperationalError
    client, calls, _, factory = reports

    async def failed_receipt_write(_report, _config):
        raise OperationalError("INSERT", {"note": "private-note", "blob": PNG}, Exception("private-db-detail"))

    monkeypatch.setattr(user_reports, "create_issue", failed_receipt_write)
    key = str(uuid4())
    response = submit(client, key=key)
    assert response.status_code == 503
    assert "private-note" not in response.text and "private-db-detail" not in response.text
    assert stored(factory)[0].status == "sending"
    assert submit(client, key=key).status_code == 503
    assert not calls


def test_screenshot_access_and_account_lifecycle(reports):
    client, _, _, factory = reports
    report_id = submit(client).json()["reportId"]
    url = f"/api/user-reports/{report_id}/screenshot"
    response = client.get(url)
    assert response.status_code == 200 and response.content == PNG
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(url, headers={"x-otdzen-buyer-id": "2", "x-otdzen-buyer-email": "two@example.test"}).status_code == 404
    assert client.get(url, headers={"x-otdzen-buyer-id": "", "x-otdzen-buyer-email": ""}).status_code == 401
    assert client.get(url, headers={"x-otdzen-operator-email": "operator@example.test", "x-otdzen-operator-role": "operator"}).status_code == 200

    async def lifecycle():
        from services.privacy.account_lifecycle import delete_buyer_account_data, export_buyer_account_data
        async with factory() as session:
            export = await export_buyer_account_data(session, 1)
            assert export["tables"]["user_reports"][0]["id"] == report_id
            assert "screenshot_bytes" not in export["tables"]["user_reports"][0]
            await delete_buyer_account_data(session, 1)
            await session.commit()
            assert await session.get(UserReport, report_id) is None
            assert await session.get(Buyer, 2) is not None
    asyncio.run(lifecycle())


def test_migration_upgrade_and_downgrade_match_model():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect

    path = Path(__file__).parent / "packages/db/alembic/versions/d18a17b09c01_add_user_reports.py"
    spec = importlib.util.spec_from_file_location("user_reports_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        Buyer.__table__.create(connection)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            inspector = inspect(connection)
            assert {column["name"] for column in inspector.get_columns("user_reports")} == set(UserReport.__table__.columns.keys())
            assert inspector.get_unique_constraints("user_reports")[0]["column_names"] == ["buyer_id", "idempotency_key"]
            migration.downgrade()
            assert "user_reports" not in inspect(connection).get_table_names()
    engine.dispose()
