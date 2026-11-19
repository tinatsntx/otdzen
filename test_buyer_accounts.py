import asyncio
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.time import utc_now
from packages.db.database import Base
from packages.db.models import Buyer
from services.api.buyer_accounts import create_buyer_account
from services.api.main import app
from services.api.operator_accounts import verify_operator_password_hash
from services.api.password_reset import create_password_reset_token
from services.api.subscriber_notifications import notify_new_subscriber, subscriber_alert_recipients
from services.messaging.adapter import SimpleEmailSendResult, email_adapter
from services.messaging.sms_consent import SMS_OPT_IN_TEXT, SMS_OPT_IN_TEXT_VERSION
from packages.db.database import get_db


@pytest.mark.parametrize("configured_default", ["free", "pro"])
@pytest.mark.parametrize("requested_tier", [None, "free", "pro", "concierge", " CoNcIeRgE ", "unknown"])
def test_public_registration_cannot_select_membership_limits(monkeypatch, configured_default, requested_tier):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        factory = async_sessionmaker(engine, expire_on_commit=False)

        async def override_db():
            async with factory() as db:
                yield db

        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("ALLOW_PASSWORD_SIGNUP", "true")
            monkeypatch.setenv("OTDZEN_DEFAULT_BUYER_PLAN", configured_default)
            payload = {"email": "signup@example.com", "legal_name": "Buyer", "password": "synthetic-password", "home_state": "TX"}
            if requested_tier is not None:
                payload["subscription_tier"] = requested_tier
            response = TestClient(app, base_url="https://api.otdzen.app").post("/api/auth/register", json=payload)
            assert response.status_code == 200, response.text
            assert response.json()["subscription_tier"] == configured_default
            async with factory() as db:
                assert (await db.execute(select(Buyer))).scalar_one().subscription_tier == configured_default
                trusted = await create_buyer_account(db, email="trusted@example.com", legal_name="Trusted Buyer",
                                                    password="synthetic-password", home_state="TX", subscription_tier="concierge")
                assert trusted.subscription_tier == "concierge"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()
    asyncio.run(scenario())


def test_knowledge_based_password_reset_never_resets_without_signed_token(monkeypatch):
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
                buyer = await create_buyer_account(
                    session,
                    email="buyer@example.com",
                    legal_name="Demo Buyer",
                    password="existing-pass-123",
                    home_state="TX",
                )
                original_hash = buyer.password_hash
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")
            client = TestClient(app, base_url="https://api.otdzen.app")
            response = client.post(
                "/api/auth/reset-password",
                json={
                    "email": "buyer@example.com",
                    "legal_name": "Demo Buyer",
                    "home_state": "TX",
                    "password": "attacker-password-456",
                },
            )
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}

            confirm_response = client.post(
                "/api/auth/reset-password/confirm",
                json={"token": "knowledge-based-fields-are-not-a-token", "password": "attacker-password-456"},
            )
            assert confirm_response.status_code in {400, 422}

            async with session_factory() as session:
                stored = (
                    await session.execute(
                        select(Buyer).where(Buyer.email == "buyer@example.com")
                    )
                ).scalar_one()
                assert stored.password_hash == original_hash
                assert verify_operator_password_hash(
                    "existing-pass-123", stored.password_hash
                ) is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_password_login_sets_buyer_session_cookie(monkeypatch):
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
                await create_buyer_account(
                    session,
                    email="cookiebuyer@example.com",
                    legal_name="Cookie Buyer",
                    password="fresh-pass-123",
                    home_state="TX",
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")
            client = TestClient(app, base_url="https://api.otdzen.app")

            response = client.post(
                "/api/auth/login",
                json={"email": "cookiebuyer@example.com", "password": "fresh-pass-123"},
            )

            assert response.status_code == 200
            assert response.json()["email"] == "cookiebuyer@example.com"
            set_cookie = response.headers.get("set-cookie", "")
            assert "otdzen_buyer_session=" in set_cookie
            assert "HttpOnly" in set_cookie or "httponly" in set_cookie.lower()

            me_response = client.get("/api/auth/me")
            assert me_response.status_code != 401
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_password_reset_email_token_resets_password_and_expires(monkeypatch):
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

        captured: dict[str, str] = {}

        async def fake_send_simple_email(**kwargs):
            captured["to_address"] = kwargs["to_address"]
            captured["body_text"] = kwargs["body_text"] or ""
            return SimpleEmailSendResult(
                provider="sendgrid",
                provider_message_id="provider-1",
                internet_message_id="internet-1",
                status_code=202,
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = await create_buyer_account(
                    session,
                    email="resetme@example.com",
                    legal_name="Reset Buyer",
                    password="original-pass-123",
                    home_state="TX",
                )
                original_session_version = buyer.session_version
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")
            monkeypatch.setenv("FRONTEND_URL", "https://otdzen.app")
            monkeypatch.setattr(email_adapter, "is_configured", lambda: True)
            monkeypatch.setattr(email_adapter, "send_simple_email", fake_send_simple_email)

            client = TestClient(app, base_url="https://api.otdzen.app")

            request_response = client.post(
                "/api/auth/reset-password",
                json={"email": "resetme@example.com"},
            )
            assert request_response.status_code == 200
            assert captured["to_address"] == "resetme@example.com"
            assert "/auth/reset?token=" in captured["body_text"]

            token = captured["body_text"].split("/auth/reset?token=", 1)[1].split()[0]

            confirm_response = client.post(
                "/api/auth/reset-password/confirm",
                json={"token": token, "password": "brand-new-pass-456"},
            )
            assert confirm_response.status_code == 200
            assert "otdzen_buyer_session=" in confirm_response.headers.get("set-cookie", "")

            async with session_factory() as session:
                stored = (
                    await session.execute(
                        select(Buyer).where(Buyer.email == "resetme@example.com")
                    )
                ).scalar_one()
                assert verify_operator_password_hash("brand-new-pass-456", stored.password_hash)
                assert stored.session_version == original_session_version + 1

            reused = client.post(
                "/api/auth/reset-password/confirm",
                json={"token": token, "password": "second-attempt-789"},
            )
            assert reused.status_code == 400

            async with session_factory() as session:
                stored = (
                    await session.execute(
                        select(Buyer).where(Buyer.email == "resetme@example.com")
                    )
                ).scalar_one()
                expired_token = create_password_reset_token(stored, now=1, ttl_seconds=1)

            expired = client.post(
                "/api/auth/reset-password/confirm",
                json={"token": expired_token, "password": "expired-pass-000"},
            )
            assert expired.status_code == 400
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_password_reset_request_does_not_leak_unknown_accounts(monkeypatch):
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

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")
            client = TestClient(app, base_url="https://api.otdzen.app")

            response = client.post(
                "/api/auth/reset-password",
                json={"email": "nobody@example.com"},
            )
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_auth_page_offers_email_password_forms_with_auth_guards():
    auth_page = (Path(__file__).parent / "apps/web/src/app/auth/page.tsx").read_text(encoding="utf-8")
    reset_page = (Path(__file__).parent / "apps/web/src/app/auth/reset/page.tsx").read_text(encoding="utf-8")
    hidden_fields = (Path(__file__).parent / "apps/web/src/components/BuyerAuthHiddenFields.tsx").read_text(encoding="utf-8")

    assert 'action="/api/buyer-session"' in auth_page
    assert 'name="password"' in auth_page
    assert 'name="email"' in auth_page
    assert "BuyerAuthHiddenFields" in auth_page
    assert 'name="home_state"' in auth_page
    assert "SmsConsentCheckbox" in auth_page
    assert 'mode="reset"' in auth_page or "mode === \"reset\"" in auth_page
    assert 'action="/api/buyer-session"' in reset_page
    assert 'name="token"' in reset_page
    assert '"reset-confirm"' in hidden_fields


def test_subscriber_alert_recipients_prefers_explicit_env(monkeypatch):
    monkeypatch.setenv("OTDZEN_SUBSCRIBER_ALERT_EMAILS", "ops@example.com, admin@example.com ")
    monkeypatch.setenv(
        "OTDZEN_OPERATOR_USERS_JSON",
        """
        [
          {
            "email": "operator@otdzen.app",
            "name": "Operator",
            "role": "admin",
            "password_hash": "example-hash",
            "active": true
          }
        ]
        """,
    )

    assert subscriber_alert_recipients() == ["ops@example.com", "admin@example.com"]


def test_register_buyer_persists_optional_sms_opt_in_evidence(monkeypatch):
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

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("ALLOW_PASSWORD_SIGNUP", "true")
            client = TestClient(app, base_url="https://api.otdzen.app")
            register_response = client.post(
                "/api/auth/register",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-forwarded-for": "198.51.100.42",
                    "user-agent": "pytest-buyer-signup/1.0",
                },
                json={
                    "email": "smsbuyer@example.com",
                    "legal_name": "SMS Buyer",
                    "password": "fresh-pass-123",
                    "home_state": "TX",
                    "phone": "214-555-0100",
                    "sms_opt_in": True,
                    "sms_opt_in_source_path": "/auth?mode=create",
                },
            )

            assert register_response.status_code == 200
            payload = register_response.json()
            assert payload["sms_opt_in"] is True
            assert payload["sms_opt_in_text_version"] == SMS_OPT_IN_TEXT_VERSION

            async with session_factory() as session:
                result = await session.execute(select(Buyer).where(Buyer.email == "smsbuyer@example.com"))
                stored = result.scalar_one()
                assert stored.sms_opt_in is True
                assert stored.sms_opt_in_text_version == SMS_OPT_IN_TEXT_VERSION
                assert stored.sms_opt_in_text == SMS_OPT_IN_TEXT
                assert stored.sms_opt_in_timestamp is not None
                assert stored.sms_opt_in_source_path == "/auth?mode=create"
                assert stored.sms_opt_in_ip == "198.51.100.42"
                assert stored.sms_opt_in_user_agent == "pytest-buyer-signup/1.0"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_password_auth_routes_disabled_in_production_by_default(monkeypatch):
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

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("RENDER", "true")
            monkeypatch.delenv("ALLOW_PASSWORD_AUTH", raising=False)
            monkeypatch.delenv("ALLOW_PASSWORD_SIGNUP", raising=False)
            client = TestClient(app, base_url="https://api.otdzen.app")

            login_response = client.post(
                "/api/auth/login",
                json={"email": "buyer@example.com", "password": "password-123"},
            )
            register_response = client.post(
                "/api/auth/register",
                json={
                    "email": "buyer@example.com",
                    "legal_name": "Buyer",
                    "password": "password-123",
                    "home_state": "TX",
                },
            )
            reset_response = client.post(
                "/api/auth/reset-password",
                json={
                    "email": "buyer@example.com",
                    "legal_name": "Buyer",
                    "password": "password-456",
                    "home_state": "TX",
                },
            )

            assert login_response.status_code == 403
            assert login_response.json()["detail"] == "Password authentication is disabled"
            assert register_response.status_code == 403
            assert register_response.json()["detail"] == "Password signup is disabled"
            assert reset_response.status_code == 403
            assert reset_response.json()["detail"] == "Password authentication is disabled"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_notify_new_subscriber_sends_internal_email(monkeypatch):
    captured: dict[str, str | None] = {}

    async def fake_send_simple_email(**kwargs):
        captured["to_address"] = kwargs["to_address"]
        captured["subject"] = kwargs["subject"]
        captured["body_text"] = kwargs["body_text"]
        return SimpleEmailSendResult(
            provider="sendgrid",
            provider_message_id="provider-1",
            internet_message_id="internet-1",
            status_code=202,
        )

    monkeypatch.setenv("OTDZEN_SUBSCRIBER_ALERT_EMAILS", "ops@example.com")
    monkeypatch.setattr(email_adapter, "is_configured", lambda: True)
    monkeypatch.setattr(email_adapter, "send_simple_email", fake_send_simple_email)

    buyer = Buyer(
        id=7,
        email="newbuyer@example.com",
        legal_name="New Buyer",
        home_state="TX",
        phone="2145550188",
        subscription_tier="pro",
    )

    delivered = asyncio.run(notify_new_subscriber(buyer))

    assert delivered == 1
    assert captured["to_address"] == "ops@example.com"
    assert captured["subject"] == "New OTDZEN subscriber: New Buyer"
    assert "Plan tier: pro" in (captured["body_text"] or "")


def test_register_buyer_notifies_ops_and_lists_new_buyers(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        notified: dict[str, str | int | None] = {}

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fake_notify_new_subscriber(buyer):
            notified["id"] = buyer.id
            notified["email"] = buyer.email
            return 1

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setattr("services.api.main.subscriber_alerts_enabled", lambda: True)
            monkeypatch.setattr("services.api.main.notify_new_subscriber", fake_notify_new_subscriber)
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("ALLOW_PASSWORD_SIGNUP", "true")

            client = TestClient(app, base_url="https://api.otdzen.app")
            register_response = client.post(
                "/api/auth/register",
                headers={"x-otdzen-internal-key": "topsecret"},
                json={
                    "email": "newbuyer@example.com",
                    "legal_name": "New Buyer",
                    "password": "fresh-pass-123",
                    "home_state": "TX",
                    "phone": "214-555-0188",
                },
            )

            assert register_response.status_code == 200
            assert register_response.json()["email"] == "newbuyer@example.com"
            assert notified == {"id": 1, "email": "newbuyer@example.com"}

            buyers_response = client.get(
                "/api/buyers",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-operator-email": "admin@example.com",
                    "x-otdzen-operator-name": "Admin",
                    "x-otdzen-operator-role": "admin",
                },
            )

            assert buyers_response.status_code == 200
            payload = buyers_response.json()
            assert len(payload) == 1
            assert payload[0]["email"] == "newbuyer@example.com"
            assert payload[0]["active_request_count"] == 0
            assert payload[0]["subscription_tier"] == "free"
            assert payload[0]["created_at"] is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_operator_buyer_list_excludes_internal_buyers_before_limit(monkeypatch):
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
                now = utc_now()
                session.add_all(
                    [
                        Buyer(
                            id=1,
                            email="live-one@example.com",
                            legal_name="Live One",
                            home_state="TX",
                            active=True,
                            created_at=now - timedelta(minutes=4),
                        ),
                        Buyer(
                            id=2,
                            email="codex-check-demo@mock.com",
                            legal_name="Codex Verification Buyer",
                            home_state="TX",
                            active=True,
                            created_at=now - timedelta(minutes=3),
                        ),
                        Buyer(
                            id=3,
                            email="demo-account@example.com",
                            legal_name="Demo Buyer",
                            home_state="TX",
                            active=True,
                            created_at=now - timedelta(minutes=2),
                        ),
                        Buyer(
                            id=4,
                            email="live-two@example.com",
                            legal_name="Live Two",
                            home_state="CA",
                            active=True,
                            created_at=now - timedelta(minutes=1),
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = TestClient(app, base_url="https://api.otdzen.app")

            response = client.get(
                "/api/buyers?limit=2",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-operator-email": "admin@example.com",
                    "x-otdzen-operator-name": "Admin",
                    "x-otdzen-operator-role": "admin",
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert [buyer["email"] for buyer in payload] == [
                "live-two@example.com",
                "live-one@example.com",
            ]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
