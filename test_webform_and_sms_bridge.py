import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from twilio.request_validator import RequestValidator

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import (
    AuditEvent,
    Buyer,
    ContactEvidence,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    Quote,
    SmsBridgeState,
    VehicleRequest,
    WebformAttempt,
    WebformRecipe,
)
from services.api.main import app, auto_send_bootstrapped_messages
from services.messaging.templates import (
    render_contact_discovery_request,
    render_initial_quote_request,
    render_sms_contact_request,
)
from services.messaging.sms_bridge import parse_sms_bridge_entities
from services.messaging.twilio_gateway import send_outbound_sms
from services.messaging.webforms import WebformExecutionResult
from services.policy.middleware import policy_service


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _twilio_headers(
    path: str,
    payload: dict[str, str],
    *,
    auth_token: str = "twilio-auth-token",
    base_url: str = "https://api.otdzen.app",
) -> dict[str, str]:
    validator = RequestValidator(auth_token)
    signature = validator.compute_signature(f"{base_url}{path}", payload)
    return {
        "x-twilio-signature": signature,
        "content-type": "application/x-www-form-urlencoded",
    }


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


def test_route_strategy_selects_webform_when_only_webform_route_exists(monkeypatch):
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
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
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


def test_sms_policy_blocks_legacy_cold_bridge_outreach_flag():
    blocked = asyncio.run(
        policy_service.evaluate_outbound_message(
            subject=None,
            body="Please reply with your salesperson email for written OTD quotes.",
            channel="sms",
            has_prior_inbound=False,
            sms_cold_outreach_allowed=True,
        )
    )
    assert blocked.allowed is False
    assert "sms_prior_inbound_required" in blocked.reasons


def test_sms_bridge_parses_dealer_opt_in_keywords():
    parsed = parse_sms_bridge_entities("QUOTE")
    assert parsed["intent"] == "opt_in"
    assert parsed["contains_opt_in"] is True
    assert parsed["opt_in_keyword"] == "quote"


def test_contact_templates_do_not_advertise_sms_opt_in_without_binding(monkeypatch):
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14695574929")
    vehicle_request = VehicleRequest(
        buyer_id=1,
        purchase_state="TX",
        make="Toyota",
        model="RAV4",
        trim="XLE Premium",
        year_range="2026",
        finance_mode=FinanceMode.CASH,
        status=RequestStatus.AWAITING_QUOTES,
    )

    initial = render_initial_quote_request(vehicle_request)
    discovery = render_contact_discovery_request(vehicle_request)
    sms_bridge = render_sms_contact_request(vehicle_request)

    assert "text QUOTE to +1 469 557 4929" not in initial.body_text
    assert "request-specific OTDZEN SMS dialogue" not in initial.body_text
    assert "text QUOTE to +1 469 557 4929" not in discovery.body_text
    assert "request-specific OTDZEN SMS dialogue" not in discovery.body_text
    assert "Thanks for opting in to OTDZEN texts" in sms_bridge.body_text
    assert "Reply STOP to opt out." in sms_bridge.body_text


def test_sms_bridge_parses_quote_dialogue_pricing():
    parsed = parse_sms_bridge_entities(
        "QUOTE MSRP $42,150 selling price $39,800 doc fee $225 tax $3,100 OTD $43,120 stock AB12"
    )

    assert parsed["intent"] == "quote_dialogue"
    assert parsed["contains_opt_in"] is True
    assert parsed["contains_quote_dialogue"] is True
    assert parsed["stock_number"] == "AB12"
    assert 43120.0 in parsed["money_amounts"]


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
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            client = _client()
            payload = {
                "From": "+1 (555) 444-1212",
                "To": "+1 (555) 123-0001",
                "Body": "Reach me at cam@citytoyota.com VIN JTEBU5JR4G1234567 stock 4412",
                "MessageSid": "SM123",
                "NumMedia": "0",
            }
            response = client.post(
                "/twilio/sms/inbound",
                headers=_twilio_headers("/twilio/sms/inbound", payload),
                data=payload,
            )
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("application/xml")
            assert "<Response" in response.text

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


def test_twilio_inbound_sms_quote_dialogue_persists_quote_evidence(monkeypatch):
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
                        external_number="+15554441212",
                        status="active",
                    )
                )
                session.add(
                    SmsBridgeState(
                        conversation_id=1,
                        masked_number_binding_id=1,
                        state="awaiting_dealer_opt_in",
                        dealer_phone="+15554441212",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            monkeypatch.delenv("OTDZEN_ENABLE_LLM_PARSER", raising=False)
            client = _client()
            payload = {
                "From": "+1 (555) 444-1212",
                "To": "+1 (555) 123-0001",
                "Body": "QUOTE MSRP $42,150 selling price $39,800 doc fee $225 tax $3,100 registration $275 OTD $43,120 stock AB12",
                "MessageSid": "SM-QUOTE-DIALOGUE-1",
                "NumMedia": "0",
            }
            response = client.post(
                "/twilio/sms/inbound",
                headers=_twilio_headers("/twilio/sms/inbound", payload),
                data=payload,
            )
            assert response.status_code == 200

            async with session_factory() as session:
                state = (await session.execute(select(SmsBridgeState))).scalar_one()
                assert state.state == "quote_dialogue"
                assert state.metadata_json["dealer_sms_opt_in_keyword"] == "quote"
                assert state.metadata_json["last_quote_dialogue"]["money_amounts"]

                conversation = await session.get(Conversation, 1)
                assert conversation is not None
                assert conversation.preferred_record_channel == "sms"
                assert conversation.channel_strategy == "sms_bridge"
                assert conversation.state == ConversationState.AWAITING_BUYER

                inbound = (
                    await session.execute(
                        select(Message)
                        .where(Message.direction == MessageDirection.INBOUND)
                        .order_by(Message.id.asc())
                    )
                ).scalar_one()
                assert inbound.intent == "quote_dialogue"
                assert inbound.parse_status == "parsed"
                assert inbound.parsed_entities_json["contains_quote_dialogue"] is True

                quote = (await session.execute(select(Quote))).scalar_one()
                assert quote.source_message_id == inbound.id
                assert quote.out_the_door_total == 43120.0

                evidence = (
                    await session.execute(select(ContactEvidence).where(ContactEvidence.evidence_type == "sms_quote_dialogue"))
                ).scalar_one()
                assert evidence.payload_json["message_id"] == inbound.id
                assert evidence.payload_json["quote_id"] == quote.id
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_twilio_inbound_sms_opt_in_releases_pending_sms_draft(monkeypatch):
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
                        external_number="+15554441212",
                        status="active",
                    )
                )
                session.add(
                    SmsBridgeState(
                        conversation_id=1,
                        masked_number_binding_id=1,
                        state="awaiting_dealer_opt_in",
                        dealer_phone="+15554441212",
                    )
                )
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="twilio_sms",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.SMS,
                        subject="SMS bridge",
                        body_text="Thanks for opting in. Reply with your email.",
                        to_address="+15554441212",
                        delivery_status="opt_in_required",
                        policy_status="opt_in_required",
                        raw_payload={
                            "sms_bridge_cold_outreach": True,
                            "sms_bridge_requires_dealer_opt_in": True,
                        },
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            client = _client()
            payload = {
                "From": "+1 (555) 444-1212",
                "To": "+1 (555) 123-0001",
                "Body": "QUOTE",
                "MessageSid": "SM-OPT-IN-1",
                "NumMedia": "0",
            }
            response = client.post(
                "/twilio/sms/inbound",
                headers=_twilio_headers("/twilio/sms/inbound", payload),
                data=payload,
            )
            assert response.status_code == 200

            async with session_factory() as session:
                state = (await session.execute(select(SmsBridgeState))).scalar_one()
                assert state.state == "opted_in"
                assert state.opt_out_at is None
                assert state.last_inbound_at is not None
                assert state.metadata_json["dealer_sms_opt_in_keyword"] == "quote"

                outbound = await session.get(Message, 1)
                assert outbound is not None
                assert outbound.delivery_status == "draft"
                assert outbound.policy_status == "pending"
                assert outbound.raw_payload["sms_bridge_requires_dealer_opt_in"] is False
                assert outbound.raw_payload["dealer_sms_opt_in_source"] == "dealer_inbound_sms_keyword"
                assert "sms_bridge_cold_outreach" not in outbound.raw_payload

                inbound = (
                    await session.execute(
                        select(Message)
                        .where(Message.direction == MessageDirection.INBOUND)
                        .order_by(Message.id.asc())
                    )
                ).scalar_one()
                assert inbound.intent == "opt_in"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_twilio_inbound_sms_opt_in_from_wrong_sender_stays_unmatched(monkeypatch):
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
                        external_number="+15554441212",
                        status="active",
                    )
                )
                session.add(
                    SmsBridgeState(
                        conversation_id=1,
                        masked_number_binding_id=1,
                        state="awaiting_dealer_opt_in",
                        dealer_phone="+15554441212",
                    )
                )
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="twilio_sms",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.SMS,
                        subject="SMS bridge",
                        body_text="Thanks for opting in. Reply with your email.",
                        to_address="+15554441212",
                        delivery_status="opt_in_required",
                        policy_status="opt_in_required",
                        raw_payload={"sms_bridge_requires_dealer_opt_in": True},
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            client = _client()
            payload = {
                "From": "+1 (555) 000-9999",
                "To": "+1 (555) 123-0001",
                "Body": "QUOTE",
                "MessageSid": "SM-WRONG-SENDER-1",
                "NumMedia": "0",
            }
            response = client.post(
                "/twilio/sms/inbound",
                headers=_twilio_headers("/twilio/sms/inbound", payload),
                data=payload,
            )
            assert response.status_code == 200

            async with session_factory() as session:
                state = (await session.execute(select(SmsBridgeState))).scalar_one()
                assert state.state == "awaiting_dealer_opt_in"
                assert state.last_inbound_at is None

                outbound = await session.get(Message, 1)
                assert outbound is not None
                assert outbound.delivery_status == "opt_in_required"
                assert outbound.policy_status == "opt_in_required"

                inbound_messages = (
                    await session.execute(select(Message).where(Message.direction == MessageDirection.INBOUND))
                ).scalars().all()
                assert inbound_messages == []

                unmatched = (
                    await session.execute(
                        select(AuditEvent).where(AuditEvent.event_type == "sms_bridge.unmatched")
                    )
                ).scalar_one()
                assert unmatched.payload_json["reason"] == "no_active_binding_for_sender"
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
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            client = _client()
            payload = {"MessageSid": "SM-STATUS-1", "SmsStatus": "delivered"}
            response = client.post(
                "/twilio/sms/status",
                headers=_twilio_headers("/twilio/sms/status", payload),
                data=payload,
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


def test_twilio_inbound_sms_rejects_invalid_signature(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
    monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
    client = _client()
    response = client.post(
        "/twilio/sms/inbound",
        headers={"content-type": "application/x-www-form-urlencoded"},
        data={"From": "+15554441212", "To": "+15551230001", "Body": "Hello", "MessageSid": "SM-bad"},
    )
    assert response.status_code == 403


def test_twilio_voice_routes_return_twiml_and_log_status(monkeypatch):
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
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            client = _client()

            inbound_payload = {
                "CallSid": "CA123",
                "CallStatus": "ringing",
                "From": "+15554441212",
                "To": "+15551230001",
            }
            inbound_response = client.post(
                "/twilio/voice/inbound",
                headers=_twilio_headers("/twilio/voice/inbound", inbound_payload),
                data=inbound_payload,
            )
            assert inbound_response.status_code == 200
            assert inbound_response.headers["content-type"].startswith("application/xml")
            assert "Thanks for calling. We handle quote coordination by text and email." in inbound_response.text
            assert "OTDZEN" not in inbound_response.text

            fallback_payload = {
                "CallSid": "CA124",
                "CallStatus": "ringing",
                "From": "+15554441212",
                "To": "+15551230001",
            }
            fallback_response = client.post(
                "/twilio/voice/fallback",
                headers=_twilio_headers("/twilio/voice/fallback", fallback_payload),
                data=fallback_payload,
            )
            assert fallback_response.status_code == 200
            assert "unable to handle your call" in fallback_response.text

            status_payload = {
                "CallSid": "CA123",
                "CallStatus": "completed",
                "From": "+15554441212",
                "To": "+15551230001",
                "Direction": "inbound",
                "CallDuration": "42",
            }
            status_response = client.post(
                "/twilio/voice/status",
                headers=_twilio_headers("/twilio/voice/status", status_payload),
                data=status_payload,
            )
            assert status_response.status_code == 200
            assert status_response.json()["status"] == "processed"

            duplicate_response = client.post(
                "/twilio/voice/status",
                headers=_twilio_headers("/twilio/voice/status", status_payload),
                data=status_payload,
            )
            assert duplicate_response.status_code == 200
            assert duplicate_response.json()["status"] == "duplicate"

            async with session_factory() as session:
                voice_events = (
                    await session.execute(
                        select(AuditEvent)
                        .where(AuditEvent.entity_type == "twilio_voice_call")
                        .order_by(AuditEvent.id.asc())
                    )
                ).scalars().all()
                assert len(voice_events) == 3
                assert voice_events[-1].event_type == "twilio_voice.status.completed"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_twilio_outbound_sms_prefers_messaging_service(monkeypatch):
    captured: dict[str, str] = {}

    class FakeMessages:
        def create(self, **kwargs):
            captured.update(kwargs)

            class _Response:
                sid = "SM999"
                status = "queued"
                to = kwargs["to"]
                from_ = None
                messaging_service_sid = kwargs.get("messaging_service_sid")
                error_code = None
                error_message = None

            return _Response()

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_MESSAGING_SERVICE_SID", "MG123")
    monkeypatch.delenv("TWILIO_PHONE_NUMBER", raising=False)
    monkeypatch.setattr("services.messaging.twilio_gateway._twilio_client", lambda: FakeClient())

    result = send_outbound_sms(
        to_number="+15554441212",
        body_text="Reply with your quote.",
        status_callback_url="https://api.otdzen.app/twilio/sms/status",
    )

    assert captured["messaging_service_sid"] == "MG123"
    assert "from_" not in captured
    assert result.provider_message_id == "SM999"


def test_auto_send_bootstrapped_messages_supports_sms(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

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
                        external_number="+15554441212",
                        status="active",
                    )
                )
                session.add(
                    SmsBridgeState(
                        conversation_id=1,
                        masked_number_binding_id=1,
                        state="awaiting_dealer_sms",
                        dealer_phone="+15554441212",
                        last_inbound_at=utc_now(),
                    )
                )
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="twilio_sms",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.SMS,
                        subject="SMS bridge",
                        body_text="Reply with your email.",
                        delivery_status="draft",
                    )
                )
                await session.commit()

            monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
            monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
            monkeypatch.setenv("TWILIO_MESSAGING_SERVICE_SID", "MG123")
            monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
            monkeypatch.setattr("services.api.main.twilio_outbound_configured", lambda: True)
            monkeypatch.setattr(
                "services.api.main.send_outbound_sms",
                lambda **_kwargs: type(
                    "FakeResult",
                    (),
                    {
                        "provider": "twilio_sms",
                        "provider_message_id": "SM-AUTO-1",
                        "request_payload": {"to": "+15554441212"},
                        "response_payload": {"status": "queued"},
                        "status_code": 201,
                        "to_address": "+15554441212",
                        "from_address": None,
                        "messaging_service_sid": "MG123",
                    },
                )(),
            )

            async with session_factory() as session:
                sent_count = await auto_send_bootstrapped_messages(session, request=None, request_id=None)
                assert sent_count == 1

            async with session_factory() as session:
                message = await session.get(Message, 1)
                assert message is not None
                assert message.provider_message_id == "SM-AUTO-1"
                assert message.delivery_status == "queued"
                assert message.sent_at is not None
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_auto_send_bootstrapped_messages_does_not_retry_failed_sms(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                await _seed_request_thread(session)
                conversation = await session.get(Conversation, 1)
                conversation.channel = ConversationChannel.SMS
                conversation.subject_line = "SMS bridge"
                conversation.thread_token = "request-1-dealer-1"
                session.add(
                    SmsBridgeState(
                        conversation_id=1,
                        state="awaiting_dealer_sms",
                        dealer_phone="+15554441212",
                    )
                )
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        provider="twilio_sms",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.SMS,
                        subject="SMS bridge",
                        body_text="Reply with your email.",
                        to_address="+15554441212",
                        delivery_status="send_failed",
                    )
                )
                await session.commit()

            send_calls = {"count": 0}

            def fail_if_called(**_kwargs):
                send_calls["count"] += 1
                raise AssertionError("send_failed SMS should not be retried automatically")

            monkeypatch.setattr("services.api.main.twilio_outbound_configured", lambda: True)
            monkeypatch.setattr("services.api.main.send_outbound_sms", fail_if_called)

            async with session_factory() as session:
                sent_count = await auto_send_bootstrapped_messages(session, request=None, request_id=None)
                assert sent_count == 0

            assert send_calls["count"] == 0
        finally:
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
