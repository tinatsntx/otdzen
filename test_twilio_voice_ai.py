import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from twilio.request_validator import RequestValidator
from starlette.websockets import WebSocketDisconnect

from services.messaging import twilio_gateway, voice_agent
from packages.core.time import utc_now
from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import (
    Buyer,
    ContactEvidence,
    Conversation,
    Dealer,
    Message,
    VehicleRequest,
    VoiceCallAttempt,
)
from packages.schemas.core import RequestCoverageOut
from services.api.main import (
    app,
    apply_voice_structured_result,
    issue_voice_relay_nonce,
    serialize_conversation,
)
from services.messaging.voice_agent import (
    VoiceRelaySession,
    extract_voice_structured_result,
    select_ivr_menu_digit,
    stream_voice_reply,
)


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _admin_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "operator@otdzen.app",
        "x-otdzen-operator-name": "Operator",
        "x-otdzen-operator-role": "admin",
    }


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


async def _seed_thread(session, *, suppress_voice: bool = False) -> None:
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
        primary_domain="citytoyota.com",
        contact_email=None,
        response_score=0.9,
        active=True,
        suppress_voice=suppress_voice,
        voice_suppression_reason="test" if suppress_voice else None,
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
        disclosure_version="email-v1-2026-03",
    )
    session.add_all([buyer, dealer, vehicle_request, conversation])
    await session.flush()


def _configure_voice_env(monkeypatch) -> None:
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
    monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
    monkeypatch.setenv("TWILIO_VOICE_ENABLED", "true")
    monkeypatch.setenv("TWILIO_VOICE_NUMBER", "+14695574929")
    monkeypatch.setenv("OTDZEN_AI_VOICE_BUSINESS_HOURS_ONLY", "false")
    monkeypatch.setenv("TWILIO_CONVERSATION_RELAY_ENABLED", "true")
    monkeypatch.setenv("TWILIO_CONVERSATION_RELAY_WS_URL", "wss://api.otdzen.app/twilio/voice/relay")
    monkeypatch.setenv("TWILIO_CONVERSATION_RELAY_VOICE_ID", "elevenlabs-test-voice")
    monkeypatch.setenv("TWILIO_CONVERSATION_RELAY_TTS_PROVIDER", "ElevenLabs")
    monkeypatch.setenv("TWILIO_CONVERSATION_RELAY_TRANSCRIPTION_PROVIDER", "Google")
    monkeypatch.setenv("TWILIO_CONVERSATION_RELAY_SPEECH_MODEL", "telephony")


def _configure_google_voice_env(monkeypatch) -> None:
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "false")
    monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.otdzen.app")
    monkeypatch.setenv("VOICE_AGENT_ENABLED", "true")
    monkeypatch.setenv("CONVERSATION_RELAY_WSS_URL", "wss://api.otdzen.app/ws/twilio/conversation-relay")
    monkeypatch.setenv("VOICE_LANGUAGE", "en-US")
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "Google")
    monkeypatch.setenv("VOICE_TTS_VOICE", "en-US-Chirp3-HD-Aoede")
    monkeypatch.setenv("VOICE_TRANSCRIPTION_PROVIDER", "Deepgram")
    monkeypatch.setenv("VOICE_SPEECH_MODEL", "nova-3-general")
    monkeypatch.setenv("VOICE_WELCOME_GREETING", "Hi, thanks for calling. How can I help?")
    monkeypatch.setenv("VOICE_SAY_PREVIEW_VOICE", "Google.en-US-Chirp3-HD-Aoede")
    twilio_gateway._request_validator.cache_clear()


async def _install_empty_db_override():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

    async def override_db():
        async with session_factory() as session:
            yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app.dependency_overrides[get_db] = override_db
    return engine


def test_inbound_voice_openai_prompt_does_not_duplicate_current_user_turn(monkeypatch):
    captured_messages: list[dict[str, str]] = []

    class FakeCompletions:
        async def create(self, **kwargs):
            captured_messages.extend(kwargs["messages"])
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="Sure, how can I help?"))])

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = FakeChat()

        def with_options(self, **kwargs):
            return self

    async def scenario():
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        monkeypatch.setenv("VOICE_AGENT_MODEL", "gpt-5-mini")
        original_client = voice_agent.AsyncOpenAI
        voice_agent.AsyncOpenAI = FakeClient
        try:
            session = voice_agent.VoiceRelaySession(attempt_id=None)
            async for _chunk, _is_last in voice_agent.stream_inbound_voice_reply(session, "Need pricing help"):
                pass
        finally:
            voice_agent.AsyncOpenAI = original_client

    asyncio.run(scenario())

    user_messages = [entry["content"] for entry in captured_messages if entry["role"] == "user"]
    assert user_messages == ["Need pricing help"]


def test_voice_ai_twiml_uses_google_conversationrelay_raw_voice(monkeypatch):
    async def scenario():
        engine = await _install_empty_db_override()
        try:
            _configure_google_voice_env(monkeypatch)
            client = _client()
            response = client.post(
                "/voice/ai",
                data={"CallSid": "CA-AI-1", "CallStatus": "ringing", "From": "+15554441212", "To": "+14695574929"},
            )
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/xml")
            assert "<ConversationRelay" in response.text
            assert 'url="wss://api.otdzen.app/ws/twilio/conversation-relay?call_sid=CA-AI-1"' in response.text
            assert 'ttsProvider="Google"' in response.text
            assert 'voice="en-US-Chirp3-HD-Aoede"' in response.text
            assert "Google.en-US-Chirp3-HD-Aoede" not in response.text
            assert 'transcriptionProvider="Deepgram"' in response.text
            assert 'speechModel="nova-3-general"' in response.text
            assert '<Parameter name="source" value="voice-ai"' in response.text
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_voice_say_preview_uses_provider_prefixed_voice_and_escapes_text(monkeypatch):
    async def scenario():
        engine = await _install_empty_db_override()
        try:
            _configure_google_voice_env(monkeypatch)
            client = _client()
            response = client.post(
                "/voice/say-preview",
                data={"CallSid": "CA-SAY-1", "text": "AT&T <quote> preview"},
            )
            assert response.status_code == 200
            assert 'voice="Google.en-US-Chirp3-HD-Aoede"' in response.text
            assert 'language="en-US"' in response.text
            assert "AT&amp;T &lt;quote&gt; preview" in response.text
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_conversation_relay_websocket_signature_validation(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
    twilio_gateway._request_validator.cache_clear()
    url = "wss://api.otdzen.app/ws/twilio/conversation-relay"
    signature = RequestValidator("twilio-auth-token").compute_signature(url, {})

    assert twilio_gateway.validate_websocket_request(url, {}) is False
    assert twilio_gateway.validate_websocket_request(url, {"x-twilio-signature": "invalid"}) is False
    assert twilio_gateway.validate_websocket_request(url, {"x-twilio-signature": signature}) is True


def test_conversation_relay_nonce_is_single_use(monkeypatch):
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
                relay_token = await issue_voice_relay_nonce(
                    session,
                    attempt_id=None,
                    call_sid="CA-NONCE-1",
                )
                await session.commit()

            _configure_google_voice_env(monkeypatch)
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "true")
            twilio_gateway._request_validator.cache_clear()
            relay_url = twilio_gateway.conversation_relay_ws_url(
                call_sid="CA-NONCE-1",
                relay_token=relay_token,
            )
            signature = RequestValidator("twilio-auth-token").compute_signature(
                relay_url, {}
            )
            headers = {"x-twilio-signature": signature}
            app.dependency_overrides[get_db] = override_db
            client = _client()

            with client.websocket_connect(relay_url, headers=headers) as websocket:
                websocket.send_json(
                    {
                        "type": "setup",
                        "sessionId": "VX-NONCE-1",
                        "callSid": "CA-NONCE-1",
                        "customParameters": {"source": "voice-ai"},
                    }
                )
                websocket.send_json({"type": "dtmf", "digit": "0"})
                assert websocket.receive_json()["type"] == "end"

            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(relay_url, headers=headers) as replay:
                    replay.receive_json()
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_voice_relay_dtmf_zero_triggers_live_handoff(monkeypatch):
    _configure_google_voice_env(monkeypatch)
    client = _client()
    with client.websocket_connect("wss://api.otdzen.app/ws/twilio/conversation-relay") as websocket:
        websocket.send_json({"type": "setup", "sessionId": "VX1", "callSid": "CA-DTMF-1", "customParameters": {"source": "voice-ai"}})
        websocket.send_json({"type": "dtmf", "digit": "0"})
        message = websocket.receive_json()

    assert message["type"] == "end"
    handoff_data = json.loads(message["handoffData"])
    assert handoff_data == {
        "reasonCode": "live-agent-requested",
        "trigger": "dtmf-0",
        "attempt_id": None,
    }


def test_voice_ivr_menu_selection_prefers_sales_path():
    selection = select_ivr_menu_digit(
        "To reach service press 1. To reach new car sales, press 2. For parts press 3."
    )

    assert selection is not None
    assert selection.digit == "2"
    assert selection.reason == "new_car_sales"


def test_voice_ivr_menu_selection_uses_operator_fallback():
    selection = select_ivr_menu_digit("For parts press 3. For all other inquiries, press 0.")

    assert selection is not None
    assert selection.digit == "0"
    assert selection.reason == "operator"


def test_outbound_voice_session_records_ivr_navigation_once():
    session = VoiceRelaySession(attempt_id=1)

    first = session.record_ivr_navigation("For service press 1. For sales press 2.")
    duplicate = session.record_ivr_navigation("For service press 1. For sales press 2.")

    assert first is not None
    assert first.send_digits == "w2"
    assert duplicate is None
    assert session.ivr_digits_sent == ["2"]
    assert "ivr_navigation: send_digits=2 reason=sales" in session.transcript_text
    assert session.latest_result.call_result == "ivr_navigation"
    assert session.turns == 0
    assert session.ivr_turns == 1


def test_outbound_voice_session_listens_through_irrelevant_ivr_prompt():
    session = VoiceRelaySession(attempt_id=1)

    listened = session.record_ivr_listen(
        "For parts, press 3. For body shop, press 4. For roadside assistance, press 5."
    )

    assert listened is True
    assert session.turns == 0
    assert session.ivr_turns == 1
    assert "ivr_navigation: listen reason=menu_prompt" in session.transcript_text
    assert session.latest_result.call_result == "ivr_navigation"


def test_outbound_voice_human_after_ivr_gets_direct_email_request():
    async def scenario():
        session = VoiceRelaySession(attempt_id=1)
        session.record_ivr_navigation("For service press 1. For new car sales press 2.")
        session.record_ivr_listen("Please hold while we connect your call.")

        chunks = [
            token
            async for token, _last in stream_voice_reply(
                session,
                "Toyota of Plano. This is Mark. How can I help you?",
            )
        ]
        spoken_reply = "".join(chunks)

        assert "Hi Mark" in spoken_reply
        assert "automated buying assistant" in spoken_reply
        assert "best email" in spoken_reply
        assert "Goodbye" not in spoken_reply
        assert session.live_human_detected is True
        assert session.live_human_name == "Mark"
        assert session.turns == 1
        assert session.live_human_turns == 1

    asyncio.run(scenario())


def test_outbound_voice_director_greeting_asks_for_transfer_or_email():
    async def scenario():
        session = VoiceRelaySession(attempt_id=1)
        session.record_ivr_navigation("For sales press 2.")

        chunks = [
            token
            async for token, _last in stream_voice_reply(
                session,
                "Mike Calvert Toyota. This is Diana. How may I direct your call?",
            )
        ]
        spoken_reply = "".join(chunks)

        assert "Hi Diana" in spoken_reply
        assert "connect me to internet sales" in spoken_reply
        assert "best email" in spoken_reply
        assert "Goodbye" not in spoken_reply

    asyncio.run(scenario())


def test_voice_ivr_menu_selection_understands_dial_operator_prompt():
    selection = select_ivr_menu_digit("For all other callers, please dial 0 for operator assistance.")

    assert selection is not None
    assert selection.digit == "0"
    assert selection.reason == "operator"


def test_outbound_voice_websocket_sends_digits_for_ivr_menu(monkeypatch):
    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def commit(self):
            return None

    async def no_attempt(*_args, **_kwargs):
        return None

    _configure_voice_env(monkeypatch)
    monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "false")
    monkeypatch.setattr("services.api.main.AsyncSessionLocal", lambda: FakeSession())
    monkeypatch.setattr("services.api.main.voice_attempt_for_call", no_attempt)
    client = _client()

    with client.websocket_connect("wss://api.otdzen.app/ws/twilio/conversation-relay?attempt_id=1") as websocket:
        websocket.send_json(
            {"type": "setup", "sessionId": "VX1", "callSid": "CA-IVR-1", "customParameters": {"attempt_id": "1"}}
        )
        websocket.send_json(
            {
                "type": "prompt",
                "last": True,
                "voicePrompt": "For service press 1. For new car sales press 2. For parts press 3.",
            }
        )
        message = websocket.receive_json()

    assert message == {"type": "sendDigits", "digits": "w2"}


def test_admin_voice_call_creation_validation_and_twilio_payload(monkeypatch):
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

        captured: dict[str, object] = {}

        def fake_send_outbound_voice_call(*, to_number: str, attempt_id: int):
            captured["to_number"] = to_number
            captured["attempt_id"] = attempt_id

            class _Result:
                provider = "twilio_voice"
                provider_call_id = "CA-CREATED-1"
                request_payload = {
                    "to": to_number,
                    "from": "+14695574929",
                    "url": f"https://api.otdzen.app/twilio/voice/outbound/twiml?attempt_id={attempt_id}",
                    "status_callback_event": ["initiated", "ringing", "answered", "completed"],
                    "machine_detection": "Enable",
                    "async_amd": "true",
                }
                response_payload = {"sid": "CA-CREATED-1", "status": "queued", "to": to_number, "from": "+14695574929"}
                status_code = 201
                to_address = to_number
                from_address = "+14695574929"

            return _Result()

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                await _seed_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            _configure_voice_env(monkeypatch)
            monkeypatch.setattr("services.api.main.send_outbound_voice_call", fake_send_outbound_voice_call)
            client = _client()

            invalid_response = client.post(
                "/api/admin/voice/calls",
                headers=_admin_headers(),
                json={"conversation_id": 1, "dealer_id": 1, "target_phone": "1234"},
            )
            assert invalid_response.status_code == 400

            response = client.post(
                "/api/admin/voice/calls",
                headers=_admin_headers(),
                json={"conversation_id": 1, "dealer_id": 1, "target_phone": "(469) 555-0123"},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["twilio_call_sid"] == "CA-CREATED-1"
            assert payload["target_phone"] == "+14695550123"
            assert captured["to_number"] == "+14695550123"

            async with session_factory() as session:
                attempts = (await session.execute(select(VoiceCallAttempt))).scalars().all()
                assert len(attempts) == 1
                assert attempts[0].from_phone == "+14695574929"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_voice_call_refuses_suppressed_dealer(monkeypatch):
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
                await _seed_thread(session, suppress_voice=True)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            _configure_voice_env(monkeypatch)
            client = _client()
            response = client.post(
                "/api/admin/voice/calls",
                headers=_admin_headers(),
                json={"conversation_id": 1, "dealer_id": 1, "target_phone": "+14695550123"},
            )
            assert response.status_code == 409
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_outbound_twiml_returns_conversationrelay(monkeypatch):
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
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="queued",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            _configure_voice_env(monkeypatch)
            client = _client()
            payload = {"CallSid": "CA-TWIML-1", "CallStatus": "in-progress", "From": "+14695574929", "To": "+14695550123"}
            response = client.post(
                "/twilio/voice/outbound/twiml?attempt_id=1",
                headers=_twilio_headers("/twilio/voice/outbound/twiml?attempt_id=1", payload),
                data=payload,
            )
            assert response.status_code == 200
            assert "<ConversationRelay" in response.text
            assert 'url="wss://api.otdzen.app/twilio/voice/relay?attempt_id=1&amp;call_sid=CA-TWIML-1&amp;relay_token=' in response.text
            assert 'ttsProvider="ElevenLabs"' in response.text
            assert 'voice="elevenlabs-test-voice"' in response.text
            assert 'transcriptionProvider="Google"' in response.text
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_outbound_conversationrelay_action_hangsup_after_normal_completion(monkeypatch):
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
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        twilio_call_sid="CA-ACTION-1",
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="in-progress",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            _configure_voice_env(monkeypatch)
            client = _client()
            payload = {
                "CallSid": "CA-ACTION-1",
                "CallStatus": "completed",
                "SessionStatus": "completed",
                "SessionDuration": "24",
                "HandoffData": json.dumps({"reasonCode": "human_contact_captured", "attempt_id": 1}),
            }
            response = client.post(
                "/twilio/voice/outbound/action?attempt_id=1",
                headers=_twilio_headers("/twilio/voice/outbound/action?attempt_id=1", payload),
                data=payload,
            )

            assert response.status_code == 200
            assert "<Hangup" in response.text
            assert "unable to start" not in response.text
            assert "voice session has ended" not in response.text
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_voice_relay_prompt_interrupt_and_structured_capture(monkeypatch):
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
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="queued",
                    )
                )
                await session.commit()

            _configure_voice_env(monkeypatch)
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "false")

            relay_session = VoiceRelaySession(attempt_id=1)
            relay_session.append_setup({"type": "setup", "sessionId": "VX1", "callSid": "CA-RELAY-1"})
            relay_session.append_interrupt({"type": "interrupt", "utteranceUntilInterrupt": "Could you give me"})
            text_messages = [
                {"type": "text", "token": token, "last": last}
                async for token, last in stream_voice_reply(
                    relay_session,
                    "This is Sam. Send it to internet@citytoyota.com stock 4412.",
                )
            ]
            assert relay_session.objective_complete is False
            first_reply = "".join(item["token"] for item in text_messages)
            assert "I heard internet at citytoyota dot com" in first_reply
            assert "Is that correct?" in first_reply
            assert relay_session.pending_contact_email == "internet@citytoyota.com"

            text_messages = [
                {"type": "text", "token": token, "last": last}
                async for token, last in stream_voice_reply(relay_session, "Yes, that's correct.")
            ]
            assert relay_session.objective_complete is True
            spoken_reply = "".join(item["token"] for item in text_messages)
            assert "internet at citytoyota dot com" in spoken_reply

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                attempt.twilio_call_sid = relay_session.call_sid
                await apply_voice_structured_result(
                    session,
                    attempt=attempt,
                    structured=relay_session.latest_result.to_dict(),
                    transcript_text=relay_session.transcript_text,
                    request=None,
                )
                await session.commit()

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                assert attempt.twilio_call_sid == "CA-RELAY-1"
                assert attempt.call_result == "human_contact_captured"
                assert attempt.followup_contact_email == "internet@citytoyota.com"
                assert attempt.stock_number == "4412"
                dealer = await session.get(Dealer, 1)
                assert dealer is not None
                assert dealer.contact_email == "internet@citytoyota.com"
                evidence = (await session.execute(select(ContactEvidence))).scalars().all()
                assert len(evidence) == 1
                drafts = (
                    await session.execute(
                        select(Message).where(
                            Message.direction == MessageDirection.OUTBOUND,
                            Message.channel == ConversationChannel.EMAIL,
                        )
                    )
                ).scalars().all()
                assert len(drafts) == 1
                assert drafts[0].to_address == "internet@citytoyota.com"
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_voice_relay_spoken_email_confirms_without_waiting_on_llm(monkeypatch):
    class SlowCompletions:
        async def create(self, **_kwargs):
            await asyncio.sleep(60)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="late"))])

    class SlowChat:
        def __init__(self):
            self.completions = SlowCompletions()

    class SlowClient:
        def __init__(self):
            self.chat = SlowChat()

    async def scenario():
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        monkeypatch.setenv("VOICE_AGENT_REPLY_TIMEOUT_MS", "250")
        original_client = voice_agent.AsyncOpenAI
        voice_agent.AsyncOpenAI = SlowClient
        try:
            relay_session = VoiceRelaySession(attempt_id=1)
            chunks = [
                token
                async for token, _last in stream_voice_reply(
                    relay_session,
                    "Send it to sales at city toyota dot com.",
                )
            ]
        finally:
            voice_agent.AsyncOpenAI = original_client
        first_reply = "".join(chunks)
        assert relay_session.objective_complete is False
        assert relay_session.pending_contact_email == "sales@citytoyota.com"
        assert "I heard sales at citytoyota dot com" in first_reply

        chunks = [
            token
            async for token, _last in stream_voice_reply(
                relay_session,
                "Yes, that's correct.",
            )
        ]
        spoken_reply = "".join(chunks)
        assert relay_session.objective_complete is True
        assert relay_session.latest_result.contact_email == "sales@citytoyota.com"
        assert "Thanks. I have sales at citytoyota dot com" in spoken_reply

    asyncio.run(asyncio.wait_for(scenario(), timeout=2))


def test_apply_voice_structured_result_does_not_persist_unconfirmed_email():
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
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="completed",
                    )
                )
                await session.commit()

            transcript = (
                "dealer: Diana_hernandez@ticketupearning.com.\n"
                "assistant: Thanks. I heard diana underscore hernandez at ticketupearning dot com. Is that correct?\n"
                "dealer: Toyota of Irving dot com."
            )
            structured = extract_voice_structured_result(transcript, fallback_result="failed")

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                await apply_voice_structured_result(
                    session,
                    attempt=attempt,
                    structured=structured.to_dict(),
                    transcript_text=transcript,
                    request=None,
                )
                await session.commit()

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                dealer = await session.get(Dealer, 1)
                drafts = (await session.execute(select(Message))).scalars().all()
                evidence = (await session.execute(select(ContactEvidence))).scalars().all()
                assert attempt is not None
                assert dealer is not None
                assert attempt.call_result == "email_confirmation_pending"
                assert attempt.followup_contact_email is None
                assert dealer.contact_email is None
                assert drafts == []
                assert evidence == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_apply_voice_structured_result_auto_sends_confirmed_voice_email(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        sent_message_ids: list[int] = []

        async def fake_send_message(db, request, *, message, conversation, dealer):
            sent_message_ids.append(message.id)
            message.sent_at = utc_now()
            message.delivery_status = "queued"
            message.policy_status = "allowed"
            message.provider = "fake_email"
            conversation.state = ConversationState.AWAITING_DEALER
            conversation.last_message_at = message.sent_at
            return {
                "status": "success",
                "sent_at": message.sent_at.isoformat(),
                "provider_message_id": "fake-message-id",
                "internet_message_id": "fake-internet-message-id",
                "provider": "fake_email",
                "to_address": message.to_address,
            }

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="completed",
                    )
                )
                await session.commit()

            monkeypatch.setattr("services.api.main.email_adapter.is_configured", lambda: True)
            monkeypatch.setattr("services.api.main.send_message_via_policy", fake_send_message)

            structured = {
                "call_result": "human_contact_captured",
                "contact_name": "Sam",
                "contact_email": "internet@citytoyota.com",
                "preferred_followup_channel": "email",
                "short_summary": "Captured Sam email internet@citytoyota.com for emailed OTD quote coordination.",
                "confidence": 0.92,
            }
            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                await apply_voice_structured_result(
                    session,
                    attempt=attempt,
                    structured=structured,
                    transcript_text="dealer_confirmed_email: internet@citytoyota.com",
                    request=None,
                )
                await session.commit()

            async with session_factory() as session:
                messages = (await session.execute(select(Message))).scalars().all()
                conversation = await session.get(Conversation, 1)
                assert len(messages) == 1
                assert messages[0].to_address == "internet@citytoyota.com"
                assert messages[0].sent_at is not None
                assert messages[0].delivery_status == "queued"
                assert messages[0].raw_payload["voice_call_attempt_id"] == 1
                assert sent_message_ids == [messages[0].id]
                assert conversation is not None
                assert conversation.state == ConversationState.AWAITING_DEALER
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_apply_voice_structured_result_is_idempotent_after_voice_send(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        send_count = 0

        async def fail_if_called(*_args, **_kwargs):
            nonlocal send_count
            send_count += 1
            raise AssertionError("already-sent voice contact message should not be sent again")

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="completed",
                    )
                )
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        provider="fake_email",
                        subject="OTD request",
                        body_text="Please send your best quote.",
                        to_address="internet@citytoyota.com",
                        raw_payload={
                            "voice_call_attempt_id": 1,
                            "source": "voice_ai_contact_capture",
                        },
                        delivery_status="queued",
                        parse_status="not_applicable",
                        policy_status="allowed",
                        sent_at=utc_now(),
                    )
                )
                await session.commit()

            monkeypatch.setattr("services.api.main.email_adapter.is_configured", lambda: True)
            monkeypatch.setattr("services.api.main.send_message_via_policy", fail_if_called)

            structured = {
                "call_result": "human_contact_captured",
                "contact_name": "Sam",
                "contact_email": "internet@citytoyota.com",
                "preferred_followup_channel": "email",
                "short_summary": "Captured Sam email internet@citytoyota.com for emailed OTD quote coordination.",
                "confidence": 0.92,
            }
            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                await apply_voice_structured_result(
                    session,
                    attempt=attempt,
                    structured=structured,
                    transcript_text="dealer_confirmed_email: internet@citytoyota.com",
                    request=None,
                )
                await session.commit()

            async with session_factory() as session:
                messages = (await session.execute(select(Message))).scalars().all()
                assert len(messages) == 1
                assert messages[0].sent_at is not None
                assert send_count == 0
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_voice_relay_domain_correction_updates_pending_email():
    async def scenario():
        session = VoiceRelaySession(attempt_id=1)
        first_reply = "".join(
            [
                token
                async for token, _last in stream_voice_reply(
                    session,
                    "Diana underscore hernandez at ticket up earning dot com.",
                )
            ]
        )
        assert "ticketupearning" in first_reply
        assert session.pending_contact_email == "diana_hernandez@ticketupearning.com"

        corrected_reply = "".join(
            [
                token
                async for token, _last in stream_voice_reply(
                    session,
                    "Toyota of Irving dot com.",
                )
            ]
        )

        assert session.pending_contact_email == "diana_hernandez@toyotaofirving.com"
        assert "toyotaofirving dot com" in corrected_reply
        assert session.objective_complete is False

    asyncio.run(scenario())


def test_voice_relay_do_not_call_overrides_pending_email_confirmation():
    async def scenario():
        session = VoiceRelaySession(attempt_id=1)
        first_reply = "".join(
            [
                token
                async for token, _last in stream_voice_reply(
                    session,
                    "Send it to sales at city toyota dot com.",
                )
            ]
        )
        assert "Is that correct?" in first_reply
        assert session.pending_contact_email == "sales@citytoyota.com"

        second_reply = "".join(
            [
                token
                async for token, _last in stream_voice_reply(
                    session,
                    "Don't call this dealership again.",
                )
            ]
        )
        assert session.objective_complete is True
        assert session.pending_contact_email is None
        assert session.latest_result.do_not_call is True
        assert session.latest_result.call_result == "do_not_call"
        assert "no further calls" in second_reply

    asyncio.run(scenario())


def test_voice_structured_result_rejects_phone_tree_email_noise():
    result = extract_voice_structured_result(
        "assistant: Could you give me the best email for internet sales? caller: extension you may dial at anytime dot assistant",
        fallback_result="failed",
    )

    assert result.call_result == "failed"
    assert result.contact_email is None


def test_voice_structured_result_requires_email_confirmation_marker():
    result = extract_voice_structured_result(
        "dealer: Diana_hernandez@ticketupearning.com.\n"
        "assistant: Thanks. I heard diana underscore hernandez at ticketupearning dot com. Is that correct?\n"
        "dealer: Toyota of Irving dot com.",
        fallback_result="failed",
    )

    assert result.call_result == "email_confirmation_pending"
    assert result.contact_email is None
    assert "did not confirm" in (result.short_summary or "")


def test_voice_structured_result_marks_unresolved_ivr_navigation():
    result = extract_voice_structured_result(
        "dealer: For service press 1. For sales press 2.\n"
        "ivr_navigation: send_digits=2 reason=sales label=sales\n"
        "dealer: Please continue to hold.",
        fallback_result="ivr_navigation",
    )

    assert result.call_result == "phone_tree_no_human"
    assert result.contact_email is None
    assert "phone tree" in (result.short_summary or "")


def test_voice_structured_result_marks_live_human_without_contact():
    result = extract_voice_structured_result(
        "dealer: For sales press 2\n"
        "ivr_navigation: send_digits=2 reason=sales label=sales\n"
        "dealer: Toyota of Plano. This is Mark. How can I help you?\n"
        "live_human_detected: name=Mark\n"
        "assistant: What is the best email for internet sales?",
        fallback_result="failed",
    )

    assert result.call_result == "live_human_no_contact"
    assert result.contact_name == "Mark"
    assert result.contact_email is None
    assert "staff member" in (result.short_summary or "")


def test_conversation_serializer_masks_invalid_contact_and_surfaces_voice_attempts():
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
                await _seed_thread(session)
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Dealer quote request",
                        body_text="Please send your best itemized out-the-door quote.",
                        to_address="extensionyoumaydial@anytime.assistant",
                        external_to="extensionyoumaydial@anytime.assistant",
                        delivery_status="invalid_contact",
                        policy_status="invalid_contact",
                        raw_payload={"invalidated_reason": "phone_tree_email_noise"},
                    )
                )
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="completed",
                        call_result="failed",
                        summary="Rejected invalid phone-tree email capture.",
                        structured_result_json={"invalid_contact_reason": "phone_tree_email_noise"},
                    )
                )
                await session.commit()

            async with session_factory() as session:
                conversation = await session.get(Conversation, 1)
                assert conversation is not None
                payload = await serialize_conversation(session, conversation)

            assert payload["messages"][0]["to_address"] is None
            assert payload["messages"][0]["external_to"] is None
            assert payload["messages"][0]["invalid_contact_reason"] == "phone_tree_email_noise"
            assert payload["voice_attempts"][0]["call_result"] == "failed"
            assert payload["voice_attempts"][0]["target_phone_masked"] == "***0123"
            assert "target_phone" not in payload["voice_attempts"][0]
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_request_coverage_schema_retains_voice_attempt_fields():
    payload = {
        "purchase_state": "TX",
        "search_city": "Dallas",
        "radius_miles": 250,
        "total_matching_dealers": 1,
        "in_search_area_dealers": 1,
        "dealers": [
            {
                "dealer": {"id": 1, "rooftop_name": "City Toyota"},
                "within_search_area": True,
                "approximate_distance_miles": 12.5,
                "inventory_match_count": 0,
                "inventory_units": [],
                "conversation_id": 1,
                "outreach_status": "awaiting_reply",
                "quote_count": 0,
                "contact_email_available": True,
                "contact_discovery_attempt_count": 3,
                "contact_discovery_status": "failed",
                "contact_discovery_failure_reason": "no dealer reply",
                "contact_discovery_chat_opened": True,
                "contact_discovery_sent_prompt_count": 2,
                "contact_discovery_dealer_reply_count": 0,
                "contact_discovery_available": True,
                "voice_attempt_count": 2,
                "voice_last_attempt_at": "2026-05-18T23:51:53",
                "voice_status": "completed",
                "voice_result": "failed",
            }
        ],
    }

    coverage = RequestCoverageOut.model_validate(payload)
    dealer = coverage.dealers[0]

    assert dealer.contact_discovery_failure_reason == "no dealer reply"
    assert dealer.contact_discovery_chat_opened is True
    assert dealer.contact_discovery_sent_prompt_count == 2
    assert dealer.voice_attempt_count == 2
    assert dealer.voice_status == "completed"
    assert dealer.voice_result == "failed"


def test_voice_relay_opt_out_marks_suppression(monkeypatch):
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
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="queued",
                    )
                )
                await session.commit()

            _configure_voice_env(monkeypatch)
            monkeypatch.setenv("TWILIO_VALIDATE_SIGNATURE", "false")

            relay_session = VoiceRelaySession(attempt_id=1)
            relay_session.append_setup({"type": "setup", "sessionId": "VX1", "callSid": "CA-DNC-1"})
            chunks = [
                token
                async for token, _last in stream_voice_reply(
                    relay_session,
                    "Don't call this dealership again.",
                )
            ]
            spoken_reply = "".join(chunks)
            assert "no further calls" in spoken_reply
            assert "OTDZEN" not in spoken_reply

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                attempt.twilio_call_sid = relay_session.call_sid
                await apply_voice_structured_result(
                    session,
                    attempt=attempt,
                    structured=relay_session.latest_result.to_dict(),
                    transcript_text=relay_session.transcript_text,
                    request=None,
                )
                await session.commit()

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                dealer = await session.get(Dealer, 1)
                assert attempt is not None
                assert dealer is not None
                assert attempt.call_result == "do_not_call"
                assert attempt.do_not_call_requested_at is not None
                assert dealer.suppress_voice is True
                assert dealer.do_not_call is True
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_voice_amd_voicemail_and_status_dedupe(monkeypatch):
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
                await _seed_thread(session)
                session.add(
                    VoiceCallAttempt(
                        id=1,
                        conversation_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        twilio_call_sid="CA-STATUS-1",
                        target_phone="+14695550123",
                        from_phone="+14695574929",
                        status="queued",
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            _configure_voice_env(monkeypatch)
            client = _client()
            amd_payload = {"CallSid": "CA-STATUS-1", "AnsweredBy": "machine_start", "From": "+14695574929", "To": "+14695550123"}
            amd_response = client.post(
                "/twilio/voice/amd",
                headers=_twilio_headers("/twilio/voice/amd", amd_payload),
                data=amd_payload,
            )
            assert amd_response.status_code == 200
            assert amd_response.json()["answered_by"] == "machine_start"

            status_payload = {
                "CallSid": "CA-STATUS-1",
                "CallStatus": "completed",
                "From": "+14695574929",
                "To": "+14695550123",
                "CallDuration": "37",
            }
            first = client.post(
                "/twilio/voice/status",
                headers=_twilio_headers("/twilio/voice/status", status_payload),
                data=status_payload,
            )
            second = client.post(
                "/twilio/voice/status",
                headers=_twilio_headers("/twilio/voice/status", status_payload),
                data=status_payload,
            )
            assert first.json()["status"] == "processed"
            assert second.json()["status"] == "duplicate"
            stale_payload = {
                **status_payload,
                "CallStatus": "ringing",
            }
            stale = client.post(
                "/twilio/voice/status",
                headers=_twilio_headers("/twilio/voice/status", stale_payload),
                data=stale_payload,
            )
            assert stale.json()["status"] == "processed"

            async with session_factory() as session:
                attempt = await session.get(VoiceCallAttempt, 1)
                assert attempt is not None
                assert attempt.status == "completed"
                assert attempt.call_result == "voicemail"
                assert attempt.duration_seconds == 37
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_voice_call_persists_failed_attempt_when_twilio_fails(monkeypatch):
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

        def fail_send(**_kwargs):
            raise RuntimeError("twilio unavailable")

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with session_factory() as session:
                await _seed_thread(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            _configure_voice_env(monkeypatch)
            monkeypatch.setattr("services.api.main.send_outbound_voice_call", fail_send)
            client = _client()
            response = client.post(
                "/api/admin/voice/calls",
                headers=_admin_headers(),
                json={"conversation_id": 1, "dealer_id": 1, "target_phone": "+14695550123"},
            )
            assert response.status_code == 502
            async with session_factory() as session:
                attempt = (await session.execute(select(VoiceCallAttempt))).scalar_one()
                assert attempt.status == "failed"
                assert attempt.call_result == "failed"
                assert "twilio unavailable" in (attempt.summary or "")
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
