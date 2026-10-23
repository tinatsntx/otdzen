"""Account export + deletion round-trip and retention sweep coverage."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.core.enums import ConversationChannel, MessageDirection
from packages.db.models import (
    AuthenticatedWebhookReceipt,
    Artifact,
    Buyer,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    Message,
    MessageAttachment,
    Purchase,
    VehicleRequest,
)
from services.api.buyer_accounts import create_buyer_account
from services.api.main import app
from services.api import security


def _make_session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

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


async def _assert_deletion_preserves_other_buyer(session_factory):
    """Shared by SQLite and the isolated PostgreSQL check."""
    from services.privacy.account_lifecycle import delete_buyer_account_data, export_buyer_account_data

    buyer_id, request_id = await _seed_buyer_with_data(session_factory)
    async with session_factory() as session:
        first_conversation = (await session.execute(select(Conversation).where(Conversation.buyer_id == buyer_id))).scalar_one()
        other = Buyer(email="keepme@example.test", home_state="TX")
        session.add(other)
        await session.flush()
        other_request = VehicleRequest(buyer_id=other.id, year_range="2026", make="Toyota", model="Camry", purchase_state="TX")
        session.add(other_request)
        await session.flush()
        other_conversation = Conversation(buyer_id=other.id, vehicle_request_id=other_request.id,
            dealer_id=first_conversation.dealer_id, subject_line="Keep this conversation")
        session.add(other_conversation)
        await session.flush()
        # Legacy rows rely on the conversation for ownership. One nullable FK
        # is absent while another is present, exercising the old AND bug.
        legacy_message = Message(conversation_id=first_conversation.id, buyer_id=None,
            direction=MessageDirection.INBOUND, channel=ConversationChannel.EMAIL, body_text="Private first-buyer reply")
        other_message = Message(conversation_id=other_conversation.id, buyer_id=other.id,
            direction=MessageDirection.INBOUND, channel=ConversationChannel.EMAIL, body_text="Keep this reply")
        session.add_all([legacy_message, other_message])
        await session.flush()
        artifact = Artifact(id="review-delete-artifact", buyer_id=None, vehicle_request_id=None,
            conversation_id=first_conversation.id, filename="synthetic.txt", content_type="text/plain",
            sha256="synthetic-sha", blob_bytes=b"private", size_bytes=7)
        session.add(artifact)
        await session.flush()
        attachment = MessageAttachment(message_id=legacy_message.id, artifact_id=artifact.id,
            filename="synthetic.txt", content_type="text/plain", sha256="synthetic-sha", size_bytes=7, storage_path=artifact.id)
        session.add(attachment)
        await session.commit()
        keep_ids = other.id, other_request.id, other_conversation.id, other_message.id
        remove_ids = first_conversation.id, legacy_message.id, attachment.id

    async with session_factory() as session:
        export = await export_buyer_account_data(session, buyer_id)
        assert {r["body_text"] for r in export["tables"]["messages"]} == {"Here is your quote", "Private first-buyer reply"}
        assert len(export["tables"]["artifacts"]) == 1
        await delete_buyer_account_data(session, buyer_id)
        await session.rollback()
        assert await session.get(Buyer, buyer_id) is not None
        assert await session.get(Artifact, "review-delete-artifact") is not None

    async with session_factory() as session:
        counts = await delete_buyer_account_data(session, buyer_id)
        await session.commit()
        assert counts["messages"] == 2
        assert counts["artifacts"] == counts["message_attachments"] == 1
        for model, identifier in ((Buyer, buyer_id), (VehicleRequest, request_id),
            (Conversation, remove_ids[0]), (Message, remove_ids[1]), (MessageAttachment, remove_ids[2]),
            (Artifact, "review-delete-artifact")):
            assert await session.get(model, identifier) is None
        for model, identifier in zip((Buyer, VehicleRequest, Conversation, Message), keep_ids):
            assert await session.get(model, identifier) is not None
        assert (await session.execute(select(Dealer))).scalars().all()


def test_deletion_keeps_scope_after_nullable_links_are_cleared():
    async def run():
        engine, factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            await _assert_deletion_preserves_other_buyer(factory)
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_account_deletion_preserves_financial_history(monkeypatch):
    monkeypatch.setenv("ALLOW_PASSWORD_AUTH", "true")

    async def run():
        engine, factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            buyer_id, request_id = await _seed_buyer_with_data(factory)
            async with factory() as db:
                db.add(Purchase(buyer_id=buyer_id, vehicle_request_id=request_id,
                    package_id="deal_check_pass", package_catalog_version="synthetic",
                    amount_cents=1900, idempotency_key="retained-payment", status="refunded",
                    entitlement_status="revoked", mode="test"))
                await db.commit()
            app.dependency_overrides[get_db] = _override_db(factory)
            monkeypatch.setattr(security, "AsyncSessionLocal", factory)
            client = TestClient(app, base_url="https://api.otdzen.app")
            assert client.post("/api/auth/login", json={"email":"deleteme@example.com", "password":"pass-word-123"}).status_code == 200
            result = client.request("DELETE", "/api/account", json={"confirm":"DELETE", "password":"pass-word-123"})
            assert result.status_code == 409
            assert "retained" in result.json()["detail"]
            async with factory() as db:
                assert await db.get(Buyer, buyer_id) is not None
                assert await db.get(VehicleRequest, request_id) is not None
                assert (await db.execute(select(Purchase))).scalar_one().status == "refunded"
                assert (await db.execute(select(Message))).scalar_one().body_text == "Here is your quote"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()
    asyncio.run(run())


def test_account_export_returns_buyer_scoped_data_without_secrets(monkeypatch):
    async def scenario():
        engine, session_factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            buyer_id, _ = await _seed_buyer_with_data(session_factory)

            app.dependency_overrides[get_db] = _override_db(session_factory)
            monkeypatch.setattr(security, "AsyncSessionLocal", session_factory)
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


def test_account_delete_requires_confirmation_and_round_trips(monkeypatch):
    async def scenario():
        engine, session_factory = _make_session_factory()
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            buyer_id, request_id = await _seed_buyer_with_data(session_factory)

            app.dependency_overrides[get_db] = _override_db(session_factory)
            monkeypatch.setattr(security, "AsyncSessionLocal", session_factory)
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
