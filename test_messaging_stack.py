import asyncio
import base64
import json
import time
from datetime import datetime
from email.message import EmailMessage

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    FinanceMode,
    MessageDirection,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.core.enums import QuoteStatus
from packages.db.models import (
    Artifact,
    AuditEvent,
    Buyer,
    BuyerNotificationDelivery,
    Conversation,
    Dealer,
    DealerEventTag,
    EmailDeliveryEvent,
    Message,
    MessageAttachment,
    Quote,
    VehicleRequest,
)
from packages.schemas.core import QuoteParseResult
from services.api.main import app, email_adapter, poll_imap_inbox
from services.messaging.adapter import (
    ImapEnvelope,
    MessagingAdapter,
    OutboundSendResult,
    PrivateEmailProvider,
    SendGridProvider,
)
from services.messaging.threading import build_conversation_reply_alias, match_conversation_for_inbound


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer",
    }


def _legacy_webhook_headers() -> dict[str, str]:
    return {"x-otdzen-webhook-secret": "webhooksecret"}


def _sendgrid_signing_material() -> tuple[ec.EllipticCurvePrivateKey, str]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_der = private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, base64.b64encode(public_der).decode("ascii")


def _signed_sendgrid_headers(
    private_key: ec.EllipticCurvePrivateKey,
    *,
    timestamp: str,
    payload: bytes,
    content_type: str,
) -> dict[str, str]:
    signature = private_key.sign(
        timestamp.encode("utf-8") + payload,
        ec.ECDSA(hashes.SHA256()),
    )
    return {
        "content-type": content_type,
        "x-twilio-email-event-webhook-signature": base64.b64encode(signature).decode("ascii"),
        "x-twilio-email-event-webhook-timestamp": timestamp,
    }


def _multipart_form_body(
    fields: dict[str, str | bytes],
    *,
    boundary: str,
) -> bytes:
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("ascii"),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("ascii"),
                value.encode("utf-8") if isinstance(value, str) else value,
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(chunks)


def _tiny_pdf_bytes(text: str) -> bytes:
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET\n".encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"endstream\nendobj\n",
    ]
    output = b"%PDF-1.4\n"
    offsets = [0]
    for item in objects:
        offsets.append(len(output))
        output += item
    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")
    for offset in offsets[1:]:
        output += f"{offset:010d} 00000 n \n".encode("latin-1")
    output += (
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode("latin-1")
    return output


async def _seed_basic_thread(session) -> None:
    buyer = Buyer(
        id=1,
        email="buyer@example.com",
        legal_name="Buyer",
        home_state="TX",
        active=True,
    )
    dealer = Dealer(
        id=1,
        rooftop_name="City Toyota",
        group_name="City Auto",
        state="TX",
        city="Austin",
        franchise_brand="Toyota",
        primary_domain="citytoyota.com",
        contact_email="sales@citytoyota.com",
        response_score=0.9,
        active=True,
    )
    request = VehicleRequest(
        id=1,
        buyer_id=1,
        purchase_state="TX",
        make="Toyota",
        model="4Runner",
        trim="TRD Pro",
        year_range="2026",
        drivetrain="4WD",
        msrp_cap=62000,
        target_otd=39800,
        finance_mode=FinanceMode.CASH,
        radius_miles=250,
        status=RequestStatus.AWAITING_QUOTES,
    )
    conversation = Conversation(
        id=1,
        buyer_id=1,
        dealer_id=1,
        vehicle_request_id=1,
        channel=ConversationChannel.EMAIL,
        state=ConversationState.DRAFTING,
        subject_line="OTD request: 2026 Toyota 4Runner",
        dealer_email="sales@citytoyota.com",
        disclosure_version="email-v1-2026-03",
    )
    session.add_all([buyer, dealer, request, conversation])
    await session.flush()


def test_send_message_allowed_and_persisted(monkeypatch):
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

        async def fake_send_outbound(**_kwargs):
            return OutboundSendResult(
                provider="sendgrid",
                reply_to="dealer+1@reply.otdzen.com",
                provider_message_id="provider-1",
                internet_message_id="internet-1",
                request_payload={"mock": True},
                response_payload={"headers": {"X-Message-Id": "provider-1"}},
                status_code=202,
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_basic_thread(session)
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Dealer quote request",
                        body_text="Please send your best itemized out-the-door quote.",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr(email_adapter, "send_outbound", fake_send_outbound)
            client = _client()
            response = client.post("/api/messages/1/send", headers=_buyer_headers())

            assert response.status_code == 200
            payload = response.json()
            assert payload["provider_message_id"] == "provider-1"
            assert payload["internet_message_id"] == "internet-1"

            async with session_factory() as session:
                message = await session.get(Message, 1)
                assert message is not None
                assert message.sent_at is not None
                assert message.provider_message_id == "provider-1"
                assert message.delivery_status == "queued"
                assert message.raw_payload_path is not None
                assert "OTDZEN Buying Desk" in (message.body_text or "")

                event_result = await session.execute(select(EmailDeliveryEvent))
                events = event_result.scalars().all()
                assert len(events) == 1
                assert events[0].event_type == "queued"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_archive_vehicle_request_hides_it_from_active_list(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            archive_response = client.delete("/api/vehicle-requests/1", headers=_buyer_headers())
            assert archive_response.status_code == 200
            assert archive_response.json()["status"] == "abandoned"

            list_response = client.get("/api/vehicle-requests", headers=_buyer_headers())
            assert list_response.status_code == 200
            assert list_response.json() == []

            all_response = client.get("/api/vehicle-requests?include_inactive=true", headers=_buyer_headers())
            assert all_response.status_code == 200
            assert len(all_response.json()) == 1
            assert all_response.json()[0]["status"] == "abandoned"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_vehicle_request_list_orders_by_submitted_at(monkeypatch):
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
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer",
                        home_state="TX",
                        active=True,
                    )
                )
                session.add_all(
                    [
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            make="Toyota",
                            model="4Runner",
                            trim="TRD Pro",
                            year_range="2026",
                            drivetrain="4WD",
                            msrp_cap=62000,
                            target_otd=39800,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=250,
                            status=RequestStatus.AWAITING_QUOTES,
                            created_at=datetime(2026, 5, 1, 9, 0, 0),
                            updated_at=datetime(2026, 5, 14, 9, 0, 0),
                        ),
                        VehicleRequest(
                            id=2,
                            buyer_id=1,
                            purchase_state="TX",
                            make="Toyota",
                            model="RAV4",
                            trim="Hybrid XSE",
                            year_range="2026",
                            drivetrain="AWD",
                            msrp_cap=45000,
                            target_otd=42000,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=150,
                            status=RequestStatus.AWAITING_QUOTES,
                            created_at=datetime(2026, 5, 10, 9, 0, 0),
                            updated_at=datetime(2026, 5, 10, 9, 0, 0),
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            response = client.get("/api/vehicle-requests", headers=_buyer_headers())
            assert response.status_code == 200
            payload = response.json()
            assert [item["id"] for item in payload] == [2, 1]
            assert payload[0]["created_at"] == "2026-05-10T09:00:00"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_private_email_provider_sends_via_smtp_with_trace_headers(monkeypatch):
    captured: dict[str, object] = {}

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int):
            captured["host"] = host
            captured["port"] = port
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def ehlo(self):
            captured["ehlo"] = int(captured.get("ehlo", 0)) + 1

        def starttls(self, context=None):
            captured["starttls"] = context is not None

        def login(self, username: str, password: str):
            captured["login"] = (username, password)

        def send_message(self, message):
            captured["message"] = message
            return {}

    monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
    monkeypatch.setenv("EMAIL_FROM_NAME", "OTDZEN Buying Desk")
    monkeypatch.setenv("EMAIL_REPLY_TO", "quotes@otdzen.com")
    monkeypatch.setenv("SMTP_HOST", "mail.privateemail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "quotes@otdzen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret")
    monkeypatch.setenv("SMTP_USE_STARTTLS", "true")
    monkeypatch.setenv("SMTP_USE_SSL", "false")
    monkeypatch.setattr("services.messaging.adapter.smtplib.SMTP", FakeSMTP)

    provider = PrivateEmailProvider()
    monkeypatch.setattr(provider, "_append_to_sent_mailbox", lambda _raw_message: True)
    result = asyncio.run(
        provider.send_outbound(
            to_address="sales@citytoyota.com",
            subject="Dealer quote request",
            body_text="Please send your best itemized out-the-door quote.",
            conversation_id=7,
            message_id=11,
            dealer_id=3,
            vehicle_request_id=19,
        )
    )

    assert result.provider == "private_email"
    assert result.response_payload["sent_mailbox_mirrored"] is True
    assert captured["host"] == "mail.privateemail.com"
    assert captured["port"] == 587
    assert captured["login"] == ("quotes@otdzen.com", "super-secret")
    assert captured["starttls"] is True

    message = captured["message"]
    assert message["X-OTDZEN-Conversation-ID"] == "7"
    assert message["X-OTDZEN-Message-ID"] == "11"
    assert message["X-OTDZEN-Dealer-ID"] == "3"
    assert message["X-OTDZEN-Vehicle-Request-ID"] == "19"
    assert result.request_payload["headers"]["X-OTDZEN-Comms-Provider"] == "private_email"


def test_imap_poll_seconds_enforces_safe_minimum(monkeypatch):
    monkeypatch.setenv("IMAP_POLL_SECONDS", "1")
    assert PrivateEmailProvider().imap_poll_seconds == 60


def test_email_adapter_prefers_private_email_when_configured(monkeypatch):
    monkeypatch.delenv("OTDZEN_COMMS_PROVIDER", raising=False)
    monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
    monkeypatch.setenv("SMTP_HOST", "mail.privateemail.com")
    monkeypatch.setenv("SMTP_USERNAME", "quotes@otdzen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret")

    adapter = MessagingAdapter()

    assert adapter.provider == "private_email"
    assert adapter.reply_to_address(5) == "quotes@otdzen.com"


def test_sendgrid_signature_verifier_rejects_wrong_public_key_type(monkeypatch):
    wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    wrong_public_der = wrong_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    monkeypatch.setenv(
        "SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY",
        base64.b64encode(wrong_public_der).decode("ascii"),
    )
    monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED", "false")

    assert (
        SendGridProvider().verify_event_signature(
            signature=base64.b64encode(b"not-an-ecdsa-signature").decode("ascii"),
            timestamp="1710806400",
            payload=b"[]",
        )
        is False
    )


def test_sendgrid_signature_verifier_rejects_stale_signed_timestamp(monkeypatch):
    private_key, public_key = _sendgrid_signing_material()
    monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY", public_key)
    monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED", "false")
    monkeypatch.setenv("SENDGRID_WEBHOOK_MAX_AGE_SECONDS", "300")
    payload = b"[]"
    timestamp = str(int(time.time()) - 301)
    headers = _signed_sendgrid_headers(
        private_key,
        timestamp=timestamp,
        payload=payload,
        content_type="application/json",
    )

    assert (
        SendGridProvider().verify_event_signature(
            signature=headers["x-twilio-email-event-webhook-signature"],
            timestamp=timestamp,
            payload=payload,
        )
        is False
    )


def test_signed_sendgrid_event_webhook_accepts_valid_and_rejects_invalid_without_side_effects(
    monkeypatch,
):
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
                await _seed_basic_thread(session)
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="sendgrid",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Dealer quote request",
                        body_text="Please send your best itemized out-the-door quote.",
                        provider_message_id="provider-1",
                        delivery_status="queued",
                    )
                )
                await session.commit()

            private_key, public_key = _sendgrid_signing_material()
            monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY", public_key)
            monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED", "false")
            payload = json.dumps(
                [
                    {
                        "event": "delivered",
                        "timestamp": 1710806400,
                        "message_id": "1",
                        "sg_event_id": "evt-signed-1",
                        "sg_message_id": "provider-1",
                    }
                ],
                separators=(",", ":"),
            ).encode("utf-8")
            timestamp = str(int(time.time()))
            valid_headers = _signed_sendgrid_headers(
                private_key,
                timestamp=timestamp,
                payload=payload,
                content_type="application/json",
            )
            invalid_headers = {
                **valid_headers,
                "x-twilio-email-event-webhook-signature": base64.b64encode(
                    b"invalid-signature"
                ).decode("ascii"),
            }

            app.dependency_overrides[get_db] = override_db
            client = _client()
            invalid_response = client.post(
                "/api/webhooks/sendgrid/events",
                headers=invalid_headers,
                content=payload,
            )
            assert invalid_response.status_code == 403

            async with session_factory() as session:
                message = await session.get(Message, 1)
                assert message is not None
                assert message.delivery_status == "queued"
                assert (await session.execute(select(EmailDeliveryEvent))).scalars().all() == []
                assert (await session.execute(select(AuditEvent))).scalars().all() == []

            valid_response = client.post(
                "/api/webhooks/sendgrid/events",
                headers=valid_headers,
                content=payload,
            )
            assert valid_response.status_code == 200
            assert valid_response.json()["processed"] == 1

            replay_response = client.post(
                "/api/webhooks/sendgrid/events",
                headers=valid_headers,
                content=payload,
            )
            assert replay_response.status_code == 200
            assert replay_response.json() == {
                "status": "duplicate",
                "processed": 0,
                "duplicates": 1,
                "unmatched": 0,
            }

            async with session_factory() as session:
                message = await session.get(Message, 1)
                assert message is not None
                assert message.delivery_status == "delivered"
                events = (
                    await session.execute(select(EmailDeliveryEvent))
                ).scalars().all()
                assert len(events) == 1
                assert events[0].payload_json["signature_verified"] is True
                assert (
                    events[0].payload_json["signature_scheme"]
                    == "ecdsa_sha256"
                )
                assert events[0].payload_json["raw_payload_included"] is False

                audits = (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.entity_type == "sendgrid_event_webhook"
                        )
                    )
                ).scalars().all()
                assert len(audits) == 1
                assert audits[0].payload_json["signature_verified"] is True
                assert audits[0].payload_json["signature_scheme"] == "ecdsa_sha256"
                assert "signature" not in audits[0].payload_json
                assert "public_key" not in audits[0].payload_json
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_event_webhook_updates_message_status(monkeypatch):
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
                await _seed_basic_thread(session)
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="sendgrid",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Dealer quote request",
                        body_text="Please send your best itemized out-the-door quote.",
                        provider_message_id="provider-1",
                        delivery_status="queued",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED", "true")
            client = _client()
            response = client.post(
                "/api/webhooks/sendgrid/events",
                headers={"content-type": "application/json"},
                content=json.dumps(
                    [
                        {
                            "event": "delivered",
                            "timestamp": 1710806400,
                            "message_id": "1",
                            "sg_event_id": "evt-1",
                            "sg_message_id": "provider-1",
                        }
                    ]
                ),
            )
            assert response.status_code == 200

            async with session_factory() as session:
                message = await session.get(Message, 1)
                assert message is not None
                assert message.delivery_status == "delivered"

                event_result = await session.execute(select(EmailDeliveryEvent))
                events = event_result.scalars().all()
                assert len(events) == 1
                assert events[0].provider_event_id == "evt-1"
                assert events[0].payload_json["signature_verified"] is False
                assert events[0].payload_json["signature_scheme"] is None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_sendgrid_inbound_parse_fails_closed_when_disabled(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_COMMS_PROVIDER", "sendgrid")
            monkeypatch.setenv("SENDGRID_PARSE_ENABLED", "false")
            monkeypatch.setenv("SENDGRID_PARSE_ALLOW_UNSIGNED", "true")
            response = _client().post(
                "/api/webhooks/sendgrid/inbound",
                data={
                    "to": "dealer+1@reply.otdzen.com",
                    "from": "sales@citytoyota.com",
                    "text": "OTD $40,500.",
                },
            )

            assert response.status_code == 503
            async with session_factory() as session:
                assert (
                    await session.execute(
                        select(Message).where(
                            Message.direction == MessageDirection.INBOUND
                        )
                    )
                ).scalars().all() == []
                assert (await session.execute(select(Artifact))).scalars().all() == []
                assert (await session.execute(select(AuditEvent))).scalars().all() == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_signed_sendgrid_raw_inbound_parse_ingests_reply_and_rejects_invalid_without_side_effects(
    monkeypatch,
):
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
                await _seed_basic_thread(session)
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="sendgrid",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Dealer quote request",
                        body_text="Please send your best itemized out-the-door quote.",
                        internet_message_id="<provider-1@otdzen.com>",
                        external_message_id="<provider-1@otdzen.com>",
                        provider_message_id="provider-1",
                        delivery_status="sent",
                    )
                )
                await session.commit()

            private_key, public_key = _sendgrid_signing_material()
            monkeypatch.setenv("OTDZEN_COMMS_PROVIDER", "sendgrid")
            monkeypatch.setenv("SENDGRID_PARSE_ENABLED", "true")
            monkeypatch.setenv("SENDGRID_PARSE_ALLOW_UNSIGNED", "false")
            monkeypatch.setenv("SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY", public_key)
            monkeypatch.setenv("SENDGRID_PARSE_HOSTNAME", "reply.otdzen.com")
            monkeypatch.setenv("OTDZEN_REPLY_ALIAS_SECRET", "test-reply-alias-secret")
            reply_alias = build_conversation_reply_alias(1, "reply.otdzen.com")
            assert reply_alias is not None

            raw_message = EmailMessage()
            raw_message["From"] = "Jane Sales <sales@citytoyota.com>"
            raw_message["To"] = f"OTDZEN Buying Desk <{reply_alias}>"
            raw_message["Subject"] = "Re: OTD request"
            raw_message["Message-ID"] = "<signed-reply@citytoyota.com>"
            raw_message["In-Reply-To"] = "<provider-1@otdzen.com>"
            raw_message["References"] = "<provider-1@otdzen.com>"
            raw_message.set_content(
                "Vehicle price $38,000. Tax $2,000. Doc fee $150. OTD $40,500."
            )
            raw_message.add_attachment(
                b"Vehicle price $38,000. Tax $2,000. Doc fee $150. OTD $40,500.",
                maintype="text",
                subtype="plain",
                filename="quote.txt",
            )

            boundary = "otdzen-signed-raw-boundary"
            payload = _multipart_form_body(
                {"email": raw_message.as_bytes()},
                boundary=boundary,
            )
            timestamp = str(int(time.time()))
            content_type = f"multipart/form-data; boundary={boundary}"
            valid_headers = _signed_sendgrid_headers(
                private_key,
                timestamp=timestamp,
                payload=payload,
                content_type=content_type,
            )
            invalid_headers = {
                **valid_headers,
                "x-twilio-email-event-webhook-signature": base64.b64encode(
                    b"invalid-signature"
                ).decode("ascii"),
            }

            app.dependency_overrides[get_db] = override_db
            client = _client()
            invalid_response = client.post(
                "/api/webhooks/sendgrid/inbound",
                headers=invalid_headers,
                content=payload,
            )
            assert invalid_response.status_code == 403

            async with session_factory() as session:
                assert (
                    await session.execute(
                        select(Message).where(
                            Message.direction == MessageDirection.INBOUND
                        )
                    )
                ).scalars().all() == []
                assert (await session.execute(select(Artifact))).scalars().all() == []
                assert (
                    await session.execute(select(MessageAttachment))
                ).scalars().all() == []
                assert (await session.execute(select(Quote))).scalars().all() == []
                assert (await session.execute(select(AuditEvent))).scalars().all() == []

            valid_response = client.post(
                "/api/webhooks/sendgrid/inbound",
                headers=valid_headers,
                content=payload,
            )
            assert valid_response.status_code == 200
            assert valid_response.json()["status"] in {
                "processed",
                "needs_clarification",
            }

            replay_response = client.post(
                "/api/webhooks/sendgrid/inbound",
                headers=valid_headers,
                content=payload,
            )
            assert replay_response.status_code == 200
            assert replay_response.json() == {"status": "duplicate"}

            async with session_factory() as session:
                inbound = (
                    await session.execute(
                        select(Message).where(
                            Message.direction == MessageDirection.INBOUND
                        )
                    )
                ).scalar_one()
                assert inbound.conversation_id == 1
                assert inbound.from_address == "sales@citytoyota.com"
                assert inbound.to_address == reply_alias
                assert inbound.internet_message_id == "<signed-reply@citytoyota.com>"
                assert inbound.in_reply_to == "<provider-1@otdzen.com>"
                assert "Vehicle price $38,000" in (inbound.body_text or "")

                attachment = (
                    await session.execute(select(MessageAttachment))
                ).scalar_one()
                assert attachment.message_id == inbound.id
                assert attachment.filename == "quote.txt"
                assert attachment.content_type == "text/plain"

                quote = (await session.execute(select(Quote))).scalar_one()
                assert quote.source_message_id == inbound.id
                assert quote.out_the_door_total == 40500

                audit = (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.entity_type == "sendgrid_inbound_webhook"
                        )
                    )
                ).scalar_one()
                assert audit.payload_json["signature_verified"] is True
                assert audit.payload_json["signature_scheme"] == "ecdsa_sha256"
                assert audit.payload_json["raw_mime_parsed"] is True
                assert "signature" not in audit.payload_json
                assert "public_key" not in audit.payload_json
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_inbound_parse_webhook_creates_message_and_attachment_records(monkeypatch):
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
                await _seed_basic_thread(session)
                dealer = await session.get(Dealer, 1)
                assert dealer is not None
                dealer.response_score = 0.2
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_COMMS_PROVIDER", "sendgrid")
            monkeypatch.setenv("SENDGRID_PARSE_ENABLED", "true")
            monkeypatch.setenv("SENDGRID_PARSE_ALLOW_UNSIGNED", "true")
            client = _client()
            response = client.post(
                "/api/webhooks/sendgrid/inbound",
                data={
                    "to": "dealer+1@reply.otdzen.com",
                    "from": "sales@citytoyota.com",
                    "subject": "Re: OTD request",
                    "text": "Vehicle price $38,000. Tax $2,000. Doc fee $150. OTD $40,500.",
                },
                files={
                    "attachment1": ("quote.txt", b"Vehicle price $38,000. Tax $2,000. Doc fee $150. OTD $40,500.", "text/plain")
                },
            )
            assert response.status_code == 200

            async with session_factory() as session:
                message_result = await session.execute(select(Message).where(Message.direction == MessageDirection.INBOUND))
                messages = message_result.scalars().all()
                assert len(messages) == 1
                assert messages[0].parse_status in {"parsed", "needs_clarification"}
                dealer = await session.get(Dealer, 1)
                assert dealer is not None
                assert dealer.response_score > 0.2

                attachment_result = await session.execute(select(MessageAttachment))
                assert len(attachment_result.scalars().all()) == 1

                artifact_result = await session.execute(select(Artifact))
                assert len(artifact_result.scalars().all()) >= 2
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_direct_quotes_mailbox_pdf_from_dealer_domain_matches_thread(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_COMMS_PROVIDER", "sendgrid")
            monkeypatch.setenv("SENDGRID_PARSE_ENABLED", "true")
            monkeypatch.setenv("SENDGRID_PARSE_ALLOW_UNSIGNED", "true")
            client = _client()
            response = client.post(
                "/api/webhooks/sendgrid/inbound",
                data={
                    "to": "OTDZEN Buying Desk <quotes@otdzen.com>",
                    "from": "Jane Sales <jane@citytoyota.com>",
                    "subject": "City Toyota quote attached",
                    "text": "Attached is the written quote.",
                },
                files={
                    "attachment1": (
                        "city-toyota-quote.pdf",
                        _tiny_pdf_bytes(
                            "Vehicle price $38,000. Tax $2,000. Doc fee $150. OTD $40,500. Stock 4512."
                        ),
                        "application/pdf",
                    )
                },
            )
            assert response.status_code == 200
            assert response.json()["status"] == "processed"

            async with session_factory() as session:
                message_result = await session.execute(select(Message).where(Message.direction == MessageDirection.INBOUND))
                message = message_result.scalar_one()
                assert message.conversation_id == 1
                assert message.from_address == "jane@citytoyota.com"

                attachment_result = await session.execute(select(MessageAttachment))
                attachment = attachment_result.scalar_one()
                assert attachment.content_type == "application/pdf"

                quote_result = await session.execute(select(Quote))
                quote = quote_result.scalar_one()
                assert quote.out_the_door_total == 40500
                assert quote.source_message_id == message.id
                assert quote.source_artifact_id == attachment.artifact_id
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_direct_quotes_mailbox_dealer_question_drafts_follow_up(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_COMMS_PROVIDER", "sendgrid")
            monkeypatch.setenv("SENDGRID_PARSE_ENABLED", "true")
            monkeypatch.setenv("SENDGRID_PARSE_ALLOW_UNSIGNED", "true")
            client = _client()
            response = client.post(
                "/api/webhooks/sendgrid/inbound",
                data={
                    "to": "quotes@otdzen.com",
                    "from": "Alex Manager <alex.manager@citytoyota.com>",
                    "subject": "Question about your OTD request",
                    "text": "Do you have the real buyer or is this an AI? We need to know before sending numbers.",
                },
            )
            assert response.status_code == 200
            assert response.json()["status"] == "needs_clarification"

            conversation_response = client.get("/api/conversations/1", headers=_buyer_headers())
            assert conversation_response.status_code == 200
            payload = conversation_response.json()
            inbound_message = next(message for message in payload["messages"] if message["direction"] == "inbound")
            assert inbound_message["from_address"] == "alex.manager@citytoyota.com"
            assert any(tag["tag"] == "agent_detection_or_ai_redirect" for tag in inbound_message["dealer_tags"])

            outbound_draft = next(message for message in payload["messages"] if message["direction"] == "outbound")
            assert "Yes, there is a real buyer behind this request" in (outbound_draft["body_text"] or "")
            assert outbound_draft["sent_at"] is None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_inbound_thread_match_tolerates_duplicate_reference_ids():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_basic_thread(session)
                session.add(
                    Conversation(
                        id=2,
                        buyer_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        channel=ConversationChannel.EMAIL,
                        state=ConversationState.DRAFTING,
                        subject_line="OTD request: duplicate reply",
                        dealer_email="sales@citytoyota.com",
                        disclosure_version="email-v1-2026-03",
                    )
                )
                session.add_all(
                    [
                        Message(
                            id=1,
                            conversation_id=1,
                            provider="sendgrid",
                            direction=MessageDirection.OUTBOUND,
                            channel=ConversationChannel.EMAIL,
                            subject="OTD request: old",
                            body_text="Old request",
                            internet_message_id="<shared-reference@otdzen.com>",
                        ),
                        Message(
                            id=2,
                            conversation_id=2,
                            provider="sendgrid",
                            direction=MessageDirection.OUTBOUND,
                            channel=ConversationChannel.EMAIL,
                            subject="OTD request: duplicate reply",
                            body_text="Newer request",
                            internet_message_id="<shared-reference@otdzen.com>",
                        ),
                    ]
                )
                await session.commit()

            async with session_factory() as session:
                conversation = await match_conversation_for_inbound(
                    session,
                    {
                        "from": "sales@citytoyota.com",
                        "to": "quotes@otdzen.com",
                        "subject": "Re: OTD request: duplicate reply",
                        "in_reply_to": "<shared-reference@otdzen.com>",
                    },
                )
                assert conversation is not None
                assert conversation.id == 2
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_reply_alias_requires_token_before_selecting_conversation(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_basic_thread(session)
                session.add(
                    Conversation(
                        id=2,
                        buyer_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        channel=ConversationChannel.EMAIL,
                        state=ConversationState.DRAFTING,
                        subject_line="OTD request: private alias",
                        dealer_email="sales@citytoyota.com",
                        disclosure_version="email-v1-2026-03",
                    )
                )
                await session.commit()

            monkeypatch.setenv("OTDZEN_REPLY_ALIAS_SECRET", "reply-alias-secret")
            valid_alias = build_conversation_reply_alias(2, "reply.otdzen.com")
            assert valid_alias is not None

            async with session_factory() as session:
                forged = await match_conversation_for_inbound(
                    session,
                    {
                        "from": "attacker@example.net",
                        "to": "dealer+2@reply.otdzen.com",
                        "subject": "Forged dealer reply",
                        "text": "This should not select conversation 2.",
                    },
                )
                legitimate_alias = await match_conversation_for_inbound(
                    session,
                    {
                        "from": "attacker@example.net",
                        "to": valid_alias,
                        "subject": "Reply using tokenized alias",
                        "text": "The alias token proves this address was minted by OTDZEN.",
                    },
                )

            assert forged is None
            assert legitimate_alias is not None
            assert legitimate_alias.id == 2
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_imap_poller_dedupes_seen_messages(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def fake_poll_inbound(*, max_messages: int = 20):
            assert max_messages == 20
            raw_message = (
                b"From: sales@citytoyota.com\r\n"
                b"To: dealer+1@reply.otdzen.com\r\n"
                b"Subject: Re: OTD request\r\n"
                b"Message-ID: <dealer-1>\r\n"
                b"\r\n"
                b"Vehicle price $38,000. Tax $2,000. Doc fee $150. OTD $40,500."
            )
            return [ImapEnvelope(uid="101", raw_message=raw_message)]

        original_poll = email_adapter.poll_inbound
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_basic_thread(session)
                await session.commit()

            monkeypatch.setattr(email_adapter, "poll_inbound", fake_poll_inbound)

            async with session_factory() as session:
                first = await poll_imap_inbox(session)
                second = await poll_imap_inbox(session)
                assert first["processed"] == 1
                assert second["duplicates"] == 1

                message_result = await session.execute(select(Message).where(Message.direction == MessageDirection.INBOUND))
                messages = message_result.scalars().all()
                assert len(messages) == 1
                assert messages[0].imap_uid == "101"
        finally:
            email_adapter.poll_inbound = original_poll
            await engine.dispose()

    asyncio.run(scenario())


def test_imap_poller_marks_unmatched_messages_seen(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        marked_seen: list[str] = []

        async def fake_poll_inbound(*, max_messages: int = 20):
            assert max_messages == 20
            raw_message = (
                b"From: unknown@example.com\r\n"
                b"To: quotes@otdzen.com\r\n"
                b"Subject: Noise\r\n"
                b"Message-ID: <unknown-1>\r\n"
                b"\r\n"
                b"This message should not match an OTDZEN dealer conversation."
            )
            return [ImapEnvelope(uid="202", raw_message=raw_message)]

        async def fake_mark_inbound_seen(uid: str):
            marked_seen.append(uid)
            return True

        original_poll = email_adapter.poll_inbound
        original_mark = email_adapter.mark_inbound_seen
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            monkeypatch.setattr(email_adapter, "poll_inbound", fake_poll_inbound)
            monkeypatch.setattr(email_adapter, "mark_inbound_seen", fake_mark_inbound_seen)

            async with session_factory() as session:
                result = await poll_imap_inbox(session)
                assert result == {"processed": 0, "duplicates": 0, "unmatched": 1}
                assert marked_seen == ["202"]

                message_result = await session.execute(select(Message).where(Message.direction == MessageDirection.INBOUND))
                assert message_result.scalars().all() == []
                artifact_result = await session.execute(select(Artifact))
                assert artifact_result.scalars().all() == []
        finally:
            email_adapter.poll_inbound = original_poll
            email_adapter.mark_inbound_seen = original_mark
            await engine.dispose()

    asyncio.run(scenario())


def test_imap_reply_ingestion_end_to_end_quote_leaderboard_notification(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        marked_seen: list[str] = []

        reply_body = (
            "2026 Toyota 4Runner TRD Pro\n"
            "MSRP $58,000\n"
            "Sale price $54,000\n"
            "Dealer discount $4,000\n"
            "Doc fee $225\n"
            "Sales tax $3,400\n"
            "Title registration $180\n"
            "Out the door $57,805"
        )
        raw_message = (
            b"From: sales@citytoyota.com\r\n"
            b"To: quotes@otdzen.com\r\n"
            b"Subject: Re: OTD request: 2026 Toyota 4Runner\r\n"
            b"Message-ID: <dealer-reply-1>\r\n"
            b"In-Reply-To: <otdzen-outbound-1>\r\n"
            b"References: <otdzen-outbound-1>\r\n"
            b"\r\n"
        ) + reply_body.encode("utf-8")

        async def fake_poll_inbound(*, max_messages: int = 20):
            return [ImapEnvelope(uid="301", raw_message=raw_message)]

        async def fake_mark_inbound_seen(uid: str):
            marked_seen.append(uid)
            return True

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with session_factory() as session:
            await _seed_basic_thread(session)
            session.add(Message(
                conversation_id=1,
                provider="sendgrid",
                direction=MessageDirection.OUTBOUND,
                channel=ConversationChannel.EMAIL,
                subject="OTD request: 2026 Toyota 4Runner",
                body_text="Itemized OTD quote request",
                from_address="quotes@otdzen.com",
                to_address="sales@citytoyota.com",
                internet_message_id="<otdzen-outbound-1>",
                delivery_status="sent",
                sent_at=datetime(2026, 3, 1, 12, 0, 0),
            ))
            await session.commit()

        monkeypatch.setattr(email_adapter, "poll_inbound", fake_poll_inbound)
        monkeypatch.setattr(email_adapter, "mark_inbound_seen", fake_mark_inbound_seen)

        async with session_factory() as session:
            result = await poll_imap_inbox(session)
            assert result == {"processed": 1, "duplicates": 0, "unmatched": 0}
            assert marked_seen == ["301"]

            inbound = (
                await session.execute(
                    select(Message).where(Message.direction == MessageDirection.INBOUND)
                )
            ).scalars().all()
            assert len(inbound) == 1
            assert inbound[0].conversation_id == 1
            assert inbound[0].parse_status == "parsed"

            quote = (await session.execute(select(Quote))).scalars().all()
            assert len(quote) == 1
            assert quote[0].status == QuoteStatus.VERIFIED
            assert quote[0].out_the_door_total == 57805
            assert quote[0].buyer_id == 1
            assert quote[0].source_message_id == inbound[0].id

            dealer = await session.get(Dealer, 1)
            assert dealer.response_score > 0.9

            deliveries = (
                await session.execute(
                    select(BuyerNotificationDelivery).where(
                        BuyerNotificationDelivery.notification_type == "new_quote",
                        BuyerNotificationDelivery.buyer_id == 1,
                        BuyerNotificationDelivery.source_entity_id == str(quote[0].id),
                    )
                )
            ).scalars().all()
            assert len(deliveries) == 1
            assert deliveries[0].status == "pending"
        await engine.dispose()

    asyncio.run(scenario())


def test_malformed_event_webhook_payload_is_ignored(monkeypatch):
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
            monkeypatch.setenv("SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED", "true")
            client = _client()
            response = client.post(
                "/api/webhooks/sendgrid/events",
                headers={"content-type": "application/json"},
                content="not-json",
            )

            assert response.status_code == 200
            assert response.json()["status"] == "ignored"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_low_confidence_parse_sets_needs_clarification(monkeypatch):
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

        async def fake_parse_quote_text(_raw_text: str) -> QuoteParseResult:
            return QuoteParseResult(
                comparable_score=0.4,
                parse_confidence=0.4,
                out_the_door_total=41000,
                vehicle_price=38500,
                dealer_discount=0,
                manufacturer_incentives=0,
                fees=[],
                is_ambiguous=True,
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "webhooksecret")
            monkeypatch.setattr("services.api.main.parse_quote_text", fake_parse_quote_text)
            client = _client()
            response = client.post(
                "/api/webhooks/inbound-email",
                headers=_legacy_webhook_headers(),
                json={
                    "to": "dealer+1@reply.otdzen.com",
                    "from": "sales@citytoyota.com",
                    "subject": "Re: OTD request",
                    "text": "We are at $41,000 OTD.",
                },
            )
            assert response.status_code == 200
            assert response.json()["status"] == "needs_clarification"

            async with session_factory() as session:
                result = await session.execute(select(Message).where(Message.direction == MessageDirection.INBOUND))
                messages = result.scalars().all()
                assert len(messages) == 1
                assert messages[0].parse_status == "needs_clarification"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_inbound_match_offer_claim_persists_tags_and_drafts_follow_up(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "webhooksecret")
            client = _client()
            response = client.post(
                "/api/webhooks/inbound-email",
                headers=_legacy_webhook_headers(),
                json={
                    "to": "dealer+1@reply.otdzen.com",
                    "from": "sales@citytoyota.com",
                    "subject": "Re: OTD request",
                    "text": (
                        "We will match any offer you have. Send us the competitor quote. "
                        "Our current stock 4512 OTD is $41,250."
                    ),
                },
            )
            assert response.status_code == 200
            assert response.json()["status"] == "needs_clarification"

            conversation_response = client.get("/api/conversations/1", headers=_buyer_headers())
            assert conversation_response.status_code == 200
            payload = conversation_response.json()
            assert any(tag["tag"] == "match_any_offer_claim" for tag in payload["dealer_tags"])

            inbound_message = next(message for message in payload["messages"] if message["direction"] == "inbound")
            assert inbound_message["parse_status"] == "needs_clarification"
            assert any(tag["tag"] == "match_any_offer_claim" for tag in inbound_message["dealer_tags"])

            outbound_draft = next(message for message in payload["messages"] if message["direction"] == "outbound")
            assert "Happy to compare written offers." in (outbound_draft["body_text"] or "")
            assert outbound_draft["sent_at"] is None

            async with session_factory() as session:
                tag_result = await session.execute(select(DealerEventTag).order_by(DealerEventTag.id.asc()))
                tags = tag_result.scalars().all()
                assert len(tags) >= 1
                assert tags[0].message_id is not None
                assert any(tag.tag == "match_any_offer_claim" for tag in tags)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_inbound_ai_authenticity_question_with_quoted_disclosure_drafts_identity_reply(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "webhooksecret")
            client = _client()
            response = client.post(
                "/api/webhooks/inbound-email",
                headers=_legacy_webhook_headers(),
                json={
                    "to": "dealer+1@reply.otdzen.com",
                    "from": "sales@citytoyota.com",
                    "subject": "Re: OTD request",
                    "text": (
                        "Do you have the real buyer or is this just AI?\n\n"
                        "On Mon, OTDZEN Buying Desk wrote:\n"
                        "This message was sent by OTDZEN Buying Desk, an AI-assisted vehicle buying agent."
                    ),
                },
            )
            assert response.status_code == 200

            conversation_response = client.get("/api/conversations/1", headers=_buyer_headers())
            assert conversation_response.status_code == 200
            payload = conversation_response.json()

            inbound_message = next(message for message in payload["messages"] if message["direction"] == "inbound")
            assert any(tag["tag"] == "agent_detection_or_ai_redirect" for tag in inbound_message["dealer_tags"])

            outbound_draft = next(message for message in payload["messages"] if message["direction"] == "outbound")
            assert "Yes, there is a real buyer behind this request" in (outbound_draft["body_text"] or "")
            assert "authorized AI-assisted purchase agent" in (outbound_draft["body_text"] or "")
            assert "We still need a clean itemized breakdown" not in (outbound_draft["body_text"] or "")
            assert outbound_draft["sent_at"] is None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_inbound_primary_tag_overrides_counter_with_tag_follow_up(monkeypatch):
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
                await _seed_basic_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "webhooksecret")
            client = _client()
            response = client.post(
                "/api/webhooks/inbound-email",
                headers=_legacy_webhook_headers(),
                json={
                    "to": "dealer+1@reply.otdzen.com",
                    "from": "sales@citytoyota.com",
                    "subject": "Re: OTD request",
                    "text": (
                        "Vehicle price $38,000. Mandatory protection package $3,200. Doc fee $150. Tax $2,000. "
                        "OTD $43,350. These add-ons are mandatory and already installed."
                    ),
                },
            )
            assert response.status_code == 200
            assert response.json()["status"] == "processed"

            async with session_factory() as session:
                tag_result = await session.execute(
                    select(DealerEventTag).where(DealerEventTag.tag == "mandatory_add_on_package")
                )
                tags = tag_result.scalars().all()
                assert len(tags) == 1

                message_result = await session.execute(
                    select(Message).where(Message.direction == MessageDirection.OUTBOUND).order_by(Message.id.asc())
                )
                outbound_messages = message_result.scalars().all()
                assert len(outbound_messages) == 1
                assert "Please itemize each mandatory dealer-installed product" in (outbound_messages[0].body_text or "")
                assert "The buyer is prepared to move at" not in (outbound_messages[0].body_text or "")
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_messaging_health_reports_llm_parser_status(monkeypatch):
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
            monkeypatch.setenv("OPENAI_API_KEY", "test-key")
            monkeypatch.setenv("OTDZEN_ENABLE_LLM_PARSER", "true")
            monkeypatch.setenv("OTDZEN_PARSER_MODEL", "gpt-test-mini")
            client = _client()
            response = client.get(
                "/api/admin/messaging/health",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-operator-email": "admin@example.com",
                    "x-otdzen-operator-name": "Admin",
                    "x-otdzen-operator-role": "admin",
                },
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["openai_configured"] is True
            assert payload["llm_parser_requested"] is True
            assert payload["llm_parser_enabled"] is True
            assert payload["llm_parser_model"] == "gpt-test-mini"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
