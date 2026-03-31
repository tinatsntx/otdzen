import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import (
    Buyer,
    ContactEvidence,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    VehicleRequest,
    WebformAttempt,
    WebformRecipe,
)
from services.api.main import app
from services.messaging.webforms import WebformExecutionResult
from services.policy.middleware import policy_service


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer Example",
    }


async def _seed_request_thread(session, *, dealer_email: str | None = "sales@citytoyota.com", primary_domain: str = "citytoyota.com") -> None:
    buyer = Buyer(
        id=1,
        email="buyer@example.com",
        legal_name="Buyer Example",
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
        primary_domain=primary_domain,
        contact_email=dealer_email,
        response_score=0.9,
        active=True,
    )
    vehicle_request = VehicleRequest(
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
        dealer_email=dealer_email,
        disclosure_version="email-v1-2026-03",
    )
    session.add_all([buyer, dealer, vehicle_request, conversation])
    await session.flush()


def test_route_strategy_selects_webform_when_only_webform_route_exists():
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
                await _seed_request_thread(session, dealer_email=None, primary_domain="forms.citytoyota.com")
                session.add(
                    WebformRecipe(
                        dealer_id=1,
                        dealer_domain="forms.citytoyota.com",
                        form_url="https://forms.citytoyota.com/contact",
                        version_label="v1",
                        recipe_json={"mode": "record_only"},
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            client = _client()
            response = client.post(
                "/api/conversations/1/route-strategy/select",
                headers=_buyer_headers(),
                json={"preferred_channel": "webform"},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["strategy"]["channel"] == "webform"
            assert payload["contact_point"]["channel"] == "webform"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_sms_policy_blocks_cold_outbound_and_opt_out():
    cold = asyncio.run(
        policy_service.evaluate_outbound_message(
            subject=None,
            body="Can you send your email?",
            channel="sms",
            has_prior_inbound=False,
        )
    )
    assert cold.allowed is False
    assert "sms_prior_inbound_required" in cold.reasons

    opted_out = asyncio.run(
        policy_service.evaluate_outbound_message(
            subject=None,
            body="Reply with your salesperson email",
            channel="sms",
            has_prior_inbound=True,
            sms_opted_out=True,
        )
    )
    assert opted_out.allowed is False
    assert "sms_opt_out" in opted_out.reasons


def test_twilio_inbound_sms_bootstraps_email_handoff(monkeypatch):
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
                await _seed_request_thread(session)
                session.add(
                    MaskedNumberBinding(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        buyer_id=1,
                        phone_number="+15551230001",
                        status="active",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("TWILIO_WEBHOOK_SECRET", "secret")
            client = _client()
            response = client.post(
                "/api/webhooks/twilio/sms/inbound",
                headers={"x-otdzen-webhook-secret": "secret", "content-type": "application/x-www-form-urlencoded"},
                data={
                    "From": "+1 (555) 444-1212",
                    "To": "+1 (555) 123-0001",
                    "Body": "Reach me at cam@citytoyota.com VIN JTEBU5JR4G1234567 stock 4412",
                    "MessageSid": "SM123",
                },
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["bootstrapped_email"] is True

            async with session_factory() as session:
                conversation = await session.get(Conversation, 1)
                assert conversation is not None
                assert conversation.dealer_email == "cam@citytoyota.com"

                inbound_result = await session.execute(
                    select(Message).where(Message.direction == MessageDirection.INBOUND).order_by(Message.id.asc())
                )
                inbound = inbound_result.scalar_one()
                assert inbound.channel == ConversationChannel.SMS
                assert inbound.intent == "email_capture"

                outbound_result = await session.execute(
                    select(Message)
                    .where(
                        Message.direction == MessageDirection.OUTBOUND,
                        Message.channel == ConversationChannel.EMAIL,
                    )
                    .order_by(Message.id.asc())
                )
                outbound = outbound_result.scalar_one()
                assert outbound.to_address == "cam@citytoyota.com"
                assert outbound.sent_at is None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_twilio_status_callback_updates_sms_delivery(monkeypatch):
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
                await _seed_request_thread(session)
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="twilio_sms",
                        provider_message_id="SM-STATUS-1",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.SMS,
                        subject="SMS bridge",
                        body_text="Reply with your email.",
                        delivery_status="queued",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("TWILIO_WEBHOOK_SECRET", "secret")
            client = _client()
            response = client.post(
                "/api/webhooks/twilio/sms/status",
                headers={"x-otdzen-webhook-secret": "secret", "content-type": "application/x-www-form-urlencoded"},
                data={"MessageSid": "SM-STATUS-1", "SmsStatus": "delivered"},
            )
            assert response.status_code == 200
            assert response.json()["delivery_status"] == "delivered"

            async with session_factory() as session:
                message = await session.get(Message, 1)
                assert message is not None
                assert message.delivery_status == "delivered"
                events = (await session.execute(select(EmailDeliveryEvent))).scalars().all()
                assert len(events) == 1
                assert events[0].provider == "twilio_sms"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_webform_submit_persists_attempt_and_evidence(monkeypatch):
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

        async def fake_execute_webform_recipe(*, target_url: str, recipe_json: dict, fields: dict):
            assert target_url == "https://forms.citytoyota.com/contact"
            assert fields["email"] == "quotes@otdzen.com"
            return WebformExecutionResult(
                status="submitted",
                result_json={"target_url": target_url, "field_count": len(fields)},
                screenshot_bytes=b"png-bytes",
                dom_html="<html><body>Submitted</body></html>",
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_request_thread(session, dealer_email=None, primary_domain="forms.citytoyota.com")
                session.add(
                    WebformRecipe(
                        dealer_id=1,
                        dealer_domain="forms.citytoyota.com",
                        form_url="https://forms.citytoyota.com/contact",
                        version_label="v1",
                        recipe_json={"mode": "playwright"},
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setattr("services.api.main.execute_webform_recipe", fake_execute_webform_recipe)
            client = _client()
            response = client.post(
                "/api/conversations/1/webform/submit",
                headers=_buyer_headers(),
                json={},
            )
            assert response.status_code == 200
            attempt = response.json()["attempt"]
            assert attempt["status"] == "submitted"
            assert attempt["screenshot_artifact_id"] is not None
            assert attempt["dom_artifact_id"] is not None
            assert len(attempt["evidence"]) >= 3

            async with session_factory() as session:
                attempts = (await session.execute(select(WebformAttempt))).scalars().all()
                assert len(attempts) == 1
                evidence = (await session.execute(select(ContactEvidence))).scalars().all()
                assert len(evidence) >= 3
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
