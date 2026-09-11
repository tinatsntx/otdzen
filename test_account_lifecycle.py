"""Account export + deletion round-trip and retention sweep coverage."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.core.enums import ConversationChannel, MessageDirection
from packages.db.models import (
    AuthenticatedWebhookReceipt,
    Buyer,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    Message,
    VehicleRequest,
)
from services.api.buyer_accounts import create_buyer_account
from services.api.main import app


def _make_session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    return engine, async_sessionmaker(bind=engine, expire_on_commit=False)


def _override_db(session_factory):
    async def override_db():
        async with session_factory() as session:
            yield session

    return override_db


async def _seed_buyer_with_data(session_factory):
    async with session_factory() as session:
        buyer = await create_buyer_account(
            session,
            email="deleteme@example.com",
            legal_name="Delete Me",
            password="pass-word-123",
            home_state="TX",
        )
        dealer = Dealer(rooftop_name="Dealer One", primary_domain="dealer-one.example")
        session.add(dealer)
        await session.flush()
        vehicle_request = VehicleRequest(
            buyer_id=buyer.id,
            year_range="2024-2025",
            make="Toyota",
            model="Camry",
            purchase_state="TX",
        )
        session.add(vehicle_request)
        await session.flush()
        conversation = Conversation(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            dealer_id=dealer.id,
            subject_line="Camry quote",
        )
        session.add(conversation)
        await session.flush()
        message = Message(
            conversation_id=conversation.id,
            buyer_id=buyer.id,
            direction=MessageDirection.INBOUND,
            channel=ConversationChannel.EMAIL,
            from_address="sales@dealer-one.example",
            body_text="Here is your quote",
        )
        session.add(message)
        await session.commit()
        return buyer.id, vehicle_request.id


def test_account_export_returns_buyer_scoped_data_without_secrets():
    async def scenario():
        engine, session_factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            buyer_id, _ = await _seed_buyer_with_data(session_factory)

            app.dependency_overrides[get_db] = _override_db(session_factory)
            client = TestClient(app, base_url="https://api.otdzen.app")
            login = client.post(
                "/api/auth/login",
                json={"email": "deleteme@example.com", "password": "pass-word-123"},
            )
            assert login.status_code == 200, login.text

            export = client.get("/api/account/export")
            assert export.status_code == 200
            payload = export.json()
            buyers = payload["tables"]["buyers"]
            assert len(buyers) == 1
            assert buyers[0]["email"] == "deleteme@example.com"
            assert "password_hash" not in buyers[0]
            assert len(payload["tables"]["vehicle_requests"]) == 1
            assert len(payload["tables"]["messages"]) == 1
            assert payload["tables"]["messages"][0]["body_text"] == "Here is your quote"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    import os
    os.environ["ALLOW_PASSWORD_AUTH"] = "true"
    try:
        asyncio.run(scenario())
    finally:
        os.environ.pop("ALLOW_PASSWORD_AUTH", None)


def test_account_delete_requires_confirmation_and_round_trips():
    async def scenario():
        engine, session_factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            buyer_id, request_id = await _seed_buyer_with_data(session_factory)

            app.dependency_overrides[get_db] = _override_db(session_factory)
            client = TestClient(app, base_url="https://api.otdzen.app")
            login = client.post(
                "/api/auth/login",
                json={"email": "deleteme@example.com", "password": "pass-word-123"},
            )
            assert login.status_code == 200, login.text

            unconfirmed = client.request("DELETE", "/api/account", json={"confirm": "nope"})
            assert unconfirmed.status_code == 400

            wrong_password = client.request(
                "DELETE",
                "/api/account",
                json={"confirm": "DELETE", "password": "not-the-password"},
            )
            assert wrong_password.status_code == 403

            deleted = client.request(
                "DELETE",
                "/api/account",
                json={"confirm": "DELETE", "password": "pass-word-123"},
            )
            assert deleted.status_code == 200, deleted.text
            payload = deleted.json()
            assert payload["deleted"] is True
            assert payload["tables"]["buyers"] == 1
            assert payload["tables"]["vehicle_requests"] == 1

            async with session_factory() as session:
                assert (
                    await session.execute(select(Buyer).where(Buyer.id == buyer_id))
                ).scalar_one_or_none() is None
                assert (
                    await session.execute(
                        select(VehicleRequest).where(VehicleRequest.id == request_id)
                    )
                ).scalar_one_or_none() is None
                assert (
                    await session.execute(
                        select(Message).where(Message.buyer_id == buyer_id)
                    )
                ).scalars().all() == []
                # Shared rows (dealers) must survive a buyer deletion.
                assert (
                    await session.execute(select(Dealer).where(Dealer.primary_domain == "dealer-one.example"))
                ).scalar_one() is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    import os
    os.environ["ALLOW_PASSWORD_AUTH"] = "true"
    try:
        asyncio.run(scenario())
    finally:
        os.environ.pop("ALLOW_PASSWORD_AUTH", None)


def test_retention_sweep_purges_old_delivery_events_and_receipts(monkeypatch):
    from services.privacy.retention import run_data_retention_iteration

    async def scenario():
        engine, session_factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            old = utc_now() - timedelta(days=200)
            recent = utc_now() - timedelta(days=2)
            async with session_factory() as session:
                dealer = Dealer(rooftop_name="D", primary_domain="d.example")
                session.add(dealer)
                await session.flush()
                conv = Conversation(buyer_id=None, dealer_id=dealer.id, subject_line="s")
                session.add(conv)
                await session.flush()
                msg = Message(conversation_id=conv.id, direction=MessageDirection.INBOUND, channel=ConversationChannel.EMAIL, body_text="m")
                session.add(msg)
                await session.flush()
                session.add_all(
                    [
                        EmailDeliveryEvent(
                            message_id=msg.id,
                            provider="sendgrid",
                            event_type="delivered",
                            occurred_at=old,
                            created_at=old,
                        ),
                        EmailDeliveryEvent(
                            message_id=msg.id,
                            provider="sendgrid",
                            event_type="delivered",
                            occurred_at=recent,
                            created_at=recent,
                        ),
                        AuthenticatedWebhookReceipt(
                            provider="twilio_sms_status",
                            request_digest="old-digest",
                            created_at=old,
                        ),
                        AuthenticatedWebhookReceipt(
                            provider="twilio_sms_status",
                            request_digest="new-digest",
                            created_at=recent,
                        ),
                    ]
                )
                await session.commit()

            result = await run_data_retention_iteration(
                await session_factory().__aenter__()
            )
            assert result["email_delivery_events"] == 1
            assert result["authenticated_webhook_receipts"] == 1
        finally:
            await engine.dispose()

    asyncio.run(scenario())
