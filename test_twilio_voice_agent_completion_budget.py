import asyncio
from types import SimpleNamespace

from services.messaging import voice_agent


def test_inbound_voice_openai_uses_enough_completion_budget_for_reasoning_models(monkeypatch):
    captured: dict[str, object] = {}

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="Yes, I can hear you."))])

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = FakeChat()

        def with_options(self, **kwargs):
            return self

    async def scenario() -> str | None:
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        monkeypatch.setenv("OTDZEN_PARSER_MODEL", "gpt-5-mini")
        original_client = voice_agent.AsyncOpenAI
        voice_agent.AsyncOpenAI = FakeClient
        try:
            return await voice_agent._openai_inbound_reply(voice_agent.VoiceRelaySession(attempt_id=None), "Can you hear me?")
        finally:
            voice_agent.AsyncOpenAI = original_client

    reply = asyncio.run(scenario())

    assert reply == "Yes, I can hear you."
    assert captured["max_completion_tokens"] >= 256


def test_voice_agent_completion_budget_can_be_raised(monkeypatch):
    monkeypatch.setenv("VOICE_AGENT_MAX_COMPLETION_TOKENS", "640")

    assert voice_agent.voice_agent_max_completion_tokens() == 640


def test_voice_agent_reply_timeout_can_be_lowered(monkeypatch):
    monkeypatch.setenv("VOICE_AGENT_REPLY_TIMEOUT_MS", "750")

    assert voice_agent.voice_agent_reply_timeout_seconds() == 0.75


def test_terminal_end_delay_scales_and_can_be_overridden(monkeypatch):
    monkeypatch.delenv("VOICE_TERMINAL_END_DELAY_MS", raising=False)

    short_delay = voice_agent.voice_terminal_end_delay_seconds("Thanks. Goodbye.")
    long_delay = voice_agent.voice_terminal_end_delay_seconds(" ".join(["word"] * 50))

    assert short_delay >= 3.5
    assert long_delay > short_delay

    monkeypatch.setenv("VOICE_TERMINAL_END_DELAY_MS", "8000")
    assert voice_agent.voice_terminal_end_delay_seconds("Thanks. Goodbye.") == 8


def test_tts_normalization_replaces_brand_before_speech(monkeypatch):
    monkeypatch.setenv("OTDZEN_AI_VOICE_SPOKEN_BRAND", "the buying desk")

    normalized = voice_agent.normalize_tts_text("OTDZEN and O T D Z E N both need an OTD quote.")

    assert "otdzen" not in normalized.lower()
    assert normalized == "the buying desk and the buying desk both need an out the door quote."


def test_spoken_email_candidate_requires_confirmation():
    result = voice_agent.extract_voice_structured_result(
        "dealer: Send it to sales at city toyota dot com please.",
        fallback_result="failed",
    )

    assert result.call_result == "email_confirmation_pending"
    assert result.contact_email is None


def test_confirmed_spoken_email_handles_dot_co():
    result = voice_agent.extract_voice_structured_result(
        "dealer: The email is tinatsntx at gmail dot co.\n"
        "assistant: I heard tinatsntx at gmail dot co. Is that correct?\n"
        "dealer: Yes.\n"
        "dealer_confirmed_email: tinatsntx@gmail.co",
        fallback_result="failed",
    )

    assert result.call_result == "human_contact_captured"
    assert result.contact_email == "tinatsntx@gmail.co"


def test_scripted_dealer_identity_uses_assistant_name_without_brand(monkeypatch):
    monkeypatch.setenv("OTDZEN_AI_VOICE_ASSISTANT_NAME", "Ava")
    session = voice_agent.VoiceRelaySession(attempt_id=123)

    reply = session.scripted_reply("Are you a robot?")

    assert "I am Ava" in reply
    assert "otdzen" not in reply.lower()
