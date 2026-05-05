from xml.etree import ElementTree as ET

from services.messaging import twilio_gateway


def _configure_conversation_relay(monkeypatch) -> None:
    monkeypatch.setenv("VOICE_AGENT_ENABLED", "true")
    monkeypatch.setenv("CONVERSATION_RELAY_WSS_URL", "wss://api.otdzen.app/ws/twilio/conversation-relay")
    monkeypatch.setenv("VOICE_LANGUAGE", "en-US")
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "Google")
    monkeypatch.setenv("VOICE_TTS_VOICE", "en-US-Chirp3-HD-Aoede")
    monkeypatch.setenv("VOICE_TRANSCRIPTION_PROVIDER", "Deepgram")
    monkeypatch.setenv("VOICE_SPEECH_MODEL", "nova-3-general")
    monkeypatch.setenv("VOICE_WELCOME_GREETING", "Hi, thanks for calling. How can I help?")


def test_conversation_relay_welcome_greeting_is_not_interruptible_by_default(monkeypatch):
    _configure_conversation_relay(monkeypatch)

    xml = twilio_gateway.voice_ai_response_xml(call_sid="CA-GREETING-1")

    assert 'welcomeGreetingInterruptible="none"' in xml


def test_conversation_relay_welcome_greeting_interruptible_can_be_overridden(monkeypatch):
    _configure_conversation_relay(monkeypatch)
    monkeypatch.setenv("VOICE_WELCOME_GREETING_INTERRUPTIBLE", "speech")

    xml = twilio_gateway.voice_ai_response_xml(call_sid="CA-GREETING-2")

    assert 'welcomeGreetingInterruptible="speech"' in xml


def test_conversation_relay_welcome_greeting_interruptible_rejects_invalid_values(monkeypatch):
    _configure_conversation_relay(monkeypatch)
    monkeypatch.setenv("VOICE_WELCOME_GREETING_INTERRUPTIBLE", "true")

    xml = twilio_gateway.voice_ai_response_xml(call_sid="CA-GREETING-3")

    assert 'welcomeGreetingInterruptible="none"' in xml


def test_outbound_relay_disclosure_identifies_named_assistant_without_spoken_brand(monkeypatch):
    _configure_conversation_relay(monkeypatch)

    xml = twilio_gateway.voice_outbound_relay_response_xml(attempt_id=123, call_sid="CA-DEALER-1")
    relay = ET.fromstring(xml).find("./Connect/ConversationRelay")

    assert relay is not None
    greeting = relay.attrib["welcomeGreeting"]
    assert greeting.startswith("Hi, this is Ava, an automated buying assistant")
    assert "internet sales or quote desk" in greeting
    assert "otdzen" not in greeting.lower()


def test_configured_outbound_disclosure_normalizes_spoken_brand(monkeypatch):
    _configure_conversation_relay(monkeypatch)
    monkeypatch.setenv("OTDZEN_AI_VOICE_DISCLOSURE", "Hi, this is Ava with OTDZEN calling for a shopper.")
    monkeypatch.setenv("OTDZEN_AI_VOICE_SPOKEN_BRAND", "the buying desk")

    assert twilio_gateway.voice_agent_disclosure() == "Hi, this is Ava with the buying desk calling for a shopper."
