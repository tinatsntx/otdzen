import asyncio
from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ActorType
from packages.db.database import Base, get_db
from packages.db.models import AuditEvent, OperatorUser
from services.api.main import app
from services.api import security
from services.api.audit import serialize_audit_event
from services.api.operator_accounts import (
    hash_operator_password,
    parse_stored_password_hash,
    parse_operator_users_env,
    sync_operator_users_from_env,
    verify_operator_password_hash,
)


KNOWN_PASSWORD = "otdzen-meridian-cobalt-forge-518"
KNOWN_HASH = (
    "pbkdf2_sha256$600000$2a580841caec03f2b4c0ede0e87c8eaf$"
    "b51ccaab175a70a5e01b92e7a58770d99b5c353c146190d128b1d42711ceeffa"
)


def test_parse_operator_users_env_normalizes_records(monkeypatch):
    monkeypatch.setenv(
        "OTDZEN_OPERATOR_USERS_JSON",
        """
        [
          {
            "email": " Operator@OTDZEN.app ",
            "name": "OTDZEN Operator",
            "role": "admin",
            "password_hash": "example-hash",
            "active": true
          }
        ]
        """,
    )

    parsed = parse_operator_users_env()

    assert parsed == [
        {
            "email": "operator@otdzen.app",
            "name": "OTDZEN Operator",
            "role": "admin",
            "password_hash": "example-hash",
            "active": True,
        }
    ]


def test_verify_operator_password_hash_accepts_known_password():
    assert verify_operator_password_hash(KNOWN_PASSWORD, KNOWN_HASH) is True
    assert verify_operator_password_hash("wrong-password", KNOWN_HASH) is False


def test_parse_stored_password_hash_rejects_malformed_values():
    assert parse_stored_password_hash("pbkdf2_sha256$600000$salt$digest") == (
        "pbkdf2_sha256",
        600000,
        "salt",
        "digest",
    )
    assert parse_stored_password_hash("pbkdf2_sha256$not-int$salt$digest") is None
    assert parse_stored_password_hash("pbkdf2_sha256$0$salt$digest") is None
    assert parse_stored_password_hash("pbkdf2_sha256$600000$$digest") is None
    assert parse_stored_password_hash("pbkdf2_sha256$600000$salt") is None


def test_hash_operator_password_round_trips():
    stored_hash = hash_operator_password("my-new-password", salt="fixedsalt", iterations=600000)

    assert stored_hash.startswith("pbkdf2_sha256$600000$fixedsalt$")
    assert verify_operator_password_hash("my-new-password", stored_hash) is True


def test_sync_operator_users_from_env_does_not_overwrite_existing_db_user(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            monkeypatch.setenv(
                "OTDZEN_OPERATOR_USERS_JSON",
                """
                [
                  {
                    "email": "operator@otdzen.app",
                    "name": "Bootstrap User",
                    "role": "admin",
                    "password_hash": "bootstrap-hash",
                    "active": true
                  }
                ]
                """,
            )

            async with session_factory() as session:
                changes = await sync_operator_users_from_env(session, commit=True)
                assert changes == 1

            async with session_factory() as session:
                result = await session.execute(select(OperatorUser).where(OperatorUser.email == "operator@otdzen.app"))
                operator = result.scalar_one()
                operator.password_hash = "db-managed-hash"
                operator.active = False
                await session.commit()

            async with session_factory() as session:
                changes = await sync_operator_users_from_env(session, commit=True)
                assert changes == 0

            async with session_factory() as session:
                result = await session.execute(select(OperatorUser).where(OperatorUser.email == "operator@otdzen.app"))
                operator = result.scalar_one()
                assert operator.password_hash == "db-managed-hash"
                assert operator.active is False
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_serialize_audit_event_uses_actor_name_and_iso_timestamp():
    event = AuditEvent(
        id=42,
        actor_type=ActorType.OPERATOR,
        actor_id="operator@otdzen.app",
        event_type="approval_gate.resolved",
        entity_type="approval_gate",
        entity_id="9",
        payload_json={"actor_name": "OTDZEN Operator", "action": "approve"},
        created_at=datetime(2026, 3, 16, 12, 30, 45),
    )

    serialized = serialize_audit_event(event)

    assert serialized["actor_label"] == "OTDZEN Operator"
    assert serialized["actor_type"] == "operator"
    assert serialized["created_at"] == "2026-03-16T12:30:45"


def test_versioned_operator_identity_rechecks_database_state(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                session.add(
                    OperatorUser(
                        email="admin@otdzen.app",
                        name="Admin",
                        role="admin",
                        password_hash=KNOWN_HASH,
                        active=True,
                        session_version=2,
                    )
                )
                await session.commit()

            monkeypatch.setattr(security, "AsyncSessionLocal", session_factory)
            request = SimpleNamespace(
                headers={
                    "x-otdzen-operator-email": "admin@otdzen.app",
                    "x-otdzen-operator-role": "admin",
                    "x-otdzen-operator-session-version": "2",
                },
                state=SimpleNamespace(),
            )
            assert await security._authorize_operator_identity(request) is True

            async with session_factory() as session:
                operator = (
                    await session.execute(
                        select(OperatorUser).where(
                            OperatorUser.email == "admin@otdzen.app"
                        )
                    )
                ).scalar_one()
                operator.active = False
                operator.session_version = 3
                await session.commit()

            request.state = SimpleNamespace()
            assert await security._authorize_operator_identity(request) is False
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_operator_status_and_password_rotation_revoke_existing_sessions(monkeypatch):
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
                operator = OperatorUser(
                    email="operator@otdzen.app",
                    name="Operator",
                    role="operator",
                    password_hash=KNOWN_HASH,
                    active=True,
                    session_version=1,
                )
                session.add(operator)
                await session.commit()
                operator_id = operator.id

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = TestClient(app, base_url="https://api.otdzen.app")
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-operator-email": "admin-service@otdzen.app",
                "x-otdzen-operator-name": "Admin Service",
                "x-otdzen-operator-role": "admin",
            }
            status_response = client.post(
                f"/api/operator-users/{operator_id}/status",
                headers=headers,
                json={"active": False},
            )
            assert status_response.status_code == 200
            assert status_response.json()["session_version"] == 2

            rotate_response = client.post(
                f"/api/operator-users/{operator_id}/rotate-password",
                headers=headers,
                json={"password": "rotated-password-123"},
            )
            assert rotate_response.status_code == 200
            assert rotate_response.json()["session_version"] == 3
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_operator_logout_revokes_the_presented_session(monkeypatch):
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
                    OperatorUser(
                        email="operator@otdzen.app",
                        name="Operator",
                        role="operator",
                        password_hash=KNOWN_HASH,
                        active=True,
                        session_version=1,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setattr(security, "AsyncSessionLocal", session_factory)
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-operator-email": "operator@otdzen.app",
                "x-otdzen-operator-name": "Operator",
                "x-otdzen-operator-role": "operator",
                "x-otdzen-operator-session-version": "1",
            }
            response = TestClient(
                app, base_url="https://api.otdzen.app"
            ).post(
                "/api/operator-auth/logout",
                headers=headers,
                json={
                    "email": "operator@otdzen.app",
                    "name": "Operator",
                    "role": "operator",
                },
            )
            assert response.status_code == 200

            async with session_factory() as session:
                operator = (
                    await session.execute(
                        select(OperatorUser).where(
                            OperatorUser.email == "operator@otdzen.app"
                        )
                    )
                ).scalar_one()
                assert operator.session_version == 2

            stale_request = SimpleNamespace(headers=headers, state=SimpleNamespace())
            assert await security._authorize_operator_identity(stale_request) is False
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
