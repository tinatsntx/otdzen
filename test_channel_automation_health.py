import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import (
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebformAttempt,
)
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int = 1) -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": f"buyer{buyer_id}@example.com",
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
    }


def _admin_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "operator@otdzen.app",
        "x-otdzen-operator-name": "Operator",
        "x-otdzen-operator-role": "admin",
    }


async def _seed_base(session) -> None:
    buyers = [
        Buyer(id=1, email="buyer1@example.com", legal_name="Buyer 1", home_state="TX", active=True),
        Buyer(id=2, email="buyer2@example.com", legal_name="Buyer 2", home_state="TX", active=True),
    ]
    dealers = [
        Dealer(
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
        ),
        Dealer(
            id=2,
            rooftop_name="County Toyota",
            group_name="County Auto",
            state="TX",
            city="Dallas",
            franchise_brand="Toyota",
            primary_domain="countytoyota.com",
            contact_email="sales@countytoyota.com",
            response_score=0.8,
            active=True,
        ),
    ]
    requests = [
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
        ),
        VehicleRequest(
            id=2,
            buyer_id=2,
            purchase_state="TX",
            make="Toyota",
            model="RAV4",
            trim="XLE",
            year_range="2026",
            msrp_cap=42000,
            target_otd=34200,
            finance_mode=FinanceMode.CASH,
            radius_miles=100,
            status=RequestStatus.AWAITING_QUOTES,
        ),
    ]
    conversations = [
        Conversation(
            id=1,
            buyer_id=1,
            dealer_id=1,
            vehicle_request_id=1,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.AWAITING_DEALER,
            subject_line="OTD request: 2026 Toyota 4Runner",
            dealer_email="sales@citytoyota.com",
            last_message_at=utc_now() - timedelta(days=3),
        ),
        Conversation(
            id=2,
            buyer_id=2,
            dealer_id=2,
            vehicle_request_id=2,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.ACTIVE,
            subject_line="OTD request: 2026 Toyota RAV4",
            dealer_email="sales@countytoyota.com",
        ),
    ]
    session.add_all([*buyers, *dealers, *requests, *conversations])
    await session.flush()


async def _seed_channel_records(session) -> None:
    old = utc_now() - timedelta(hours=3)
    very_old = utc_now() - timedelta(days=2)
    recent = utc_now() - timedelta(minutes=5)
    session.add_all(
        [
            Message(
                id=1,
                conversation_id=1,
                buyer_id=1,
                direction=MessageDirection.OUTBOUND,
                channel=ConversationChannel.EMAIL,
                provider="stub",
                subject="Dealer quote request",
                body_text="Please send an itemized OTD quote.",
                delivery_status="draft",
                policy_status="pending",
                created_at=old,
            ),
            Message(
                id=2,
                conversation_id=1,
                buyer_id=1,
                direction=MessageDirection.OUTBOUND,
                channel=ConversationChannel.EMAIL,
                provider="stub",
                subject="Blocked claim",
                body_text="We have the best deal.",
                delivery_status="blocked",
                policy_status="blocked",
                policy_decision_json={"reason": "unsupported_savings_claim"},
                requires_buyer_approval=True,
                created_at=recent,
            ),
            Message(
                id=3,
                conversation_id=1,
                buyer_id=1,
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                provider="sendgrid",
                subject="Quote reply",
                body_text="Attached.",
                delivery_status="received",
                received_at=recent,
                created_at=recent,
            ),
            EmailDeliveryEvent(
                message_id=1,
                provider="sendgrid",
                event_type="send_failed",
                occurred_at=recent,
                payload_json={"reason": "smtp unavailable"},
            ),
            WebformAttempt(
                conversation_id=1,
                dealer_id=1,
                provider="playwright",
                status="prepared",
                request_payload_json={"target_url": "https://citytoyota.com/contact"},
                result_json={},
                created_at=old,
            ),
            WebformAttempt(
                conversation_id=1,
                dealer_id=1,
                provider="playwright",
                status="failed",
                request_payload_json={},
                result_json={"error": "captcha"},
                created_at=recent,
            ),
            MaskedNumberBinding(
                conversation_id=1,
                dealer_id=1,
                buyer_id=1,
                phone_number="+15550001000",
                external_number="+15550001001",
                status="active",
                allocated_at=very_old,
            ),
            SmsBridgeState(
                conversation_id=1,
                state="awaiting_dealer_sms",
                dealer_phone="+15550001001",
                created_at=very_old,
                updated_at=very_old,
            ),
            VoiceCallAttempt(
                conversation_id=1,
                dealer_id=1,
                vehicle_request_id=1,
                target_phone="+15550001001",
                from_phone="+15550001000",
                status="ringing",
                call_result=None,
                started_at=old,
                created_at=old,
            ),
            VoiceCallAttempt(
                conversation_id=1,
                dealer_id=1,
                vehicle_request_id=1,
                target_phone="+15550001001",
                from_phone="+15550001000",
                status="failed",
                call_result="policy_blocked",
                structured_result_json={"rejection_reason": "do_not_call"},
                created_at=recent,
            ),
            ContactDiscoveryAttempt(
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=1,
                discovery_channel="webchat",
                status="running",
                entry_url="https://citytoyota.com",
                started_at=old,
            ),
            ContactDiscoveryAttempt(
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=1,
                discovery_channel="webchat",
                status="policy_blocked",
                failure_reason="domain policy blocked",
                started_at=recent,
                finished_at=recent,
            ),
        ]
    )
    await session.flush()


def test_request_automation_health_is_buyer_scoped_and_summarizes_channels(monkeypatch):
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
                await _seed_base(session)
                await _seed_channel_records(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            response = client.get("/api/vehicle-requests/1/automation-health", headers=_buyer_headers(1))

            assert response.status_code == 200
            payload = response.json()
            assert payload["scope"] == "request"
            assert payload["vehicle_request_id"] == 1
            channels = {channel["channel"]: channel for channel in payload["channels"]}
            assert set(channels) == {"email", "webform", "sms", "voice", "contact_discovery"}
            assert channels["email"]["pending_count"] >= 1
            assert channels["email"]["policy_blocked_count"] == 1
            assert channels["webform"]["stuck_count"] == 1
            assert channels["sms"]["stuck_count"] >= 1
            assert channels["voice"]["policy_blocked_count"] == 1
            assert channels["contact_discovery"]["stuck_count"] == 1
            assert channels["contact_discovery"]["policy_blocked_count"] == 1
            assert "raw" not in response.text.lower()

            cross_buyer = client.get("/api/vehicle-requests/2/automation-health", headers=_buyer_headers(1))
            assert cross_buyer.status_code == 404
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_automation_health_requires_authentication(monkeypatch):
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
                await _seed_base(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            response = client.get("/api/vehicle-requests/1/automation-health", headers={"x-otdzen-internal-key": "topsecret"})
            assert response.status_code == 401
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_automation_health_is_operator_protected(monkeypatch):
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
                await _seed_base(session)
                await _seed_channel_records(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            missing_operator = client.get(
                "/api/admin/automation-health",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            assert missing_operator.status_code == 403

            response = client.get("/api/admin/automation-health", headers=_admin_headers())
            assert response.status_code == 200
            payload = response.json()
            assert payload["scope"] == "global"
            assert payload["request_count"] == 2
            assert payload["channel_count"] == 5
            assert payload["total_stuck_count"] >= 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
