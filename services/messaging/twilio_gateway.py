from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from fastapi import Request
from twilio.request_validator import RequestValidator
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse


def _env_flag(name: str, *, default: bool) -> bool:
    raw_value = os.getenv(name, "").strip().lower()
    if not raw_value:
        return default
    return raw_value in {"1", "true", "yes", "on"}


def _env_first(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return default


def twilio_account_sid() -> str:
    return os.getenv("TWILIO_ACCOUNT_SID", "").strip()


def twilio_auth_token() -> str:
    return os.getenv("TWILIO_AUTH_TOKEN", "").strip()


def twilio_phone_number() -> str:
    return os.getenv("TWILIO_PHONE_NUMBER", "").strip()


def twilio_phone_number_sid() -> str:
    return os.getenv("TWILIO_PHONE_NUMBER_SID", "").strip()


def twilio_voice_number() -> str:
    return os.getenv("TWILIO_VOICE_NUMBER", "").strip() or twilio_phone_number()


def twilio_messaging_service_sid() -> str:
    return os.getenv("TWILIO_MESSAGING_SERVICE_SID", "").strip()


def twilio_webhook_base_url() -> str:
    return os.getenv("TWILIO_WEBHOOK_BASE_URL", "").strip().rstrip("/")


def twilio_validate_signature() -> bool:
    return _env_flag("TWILIO_VALIDATE_SIGNATURE", default=True)


def twilio_sms_outbound_enabled() -> bool:
    return _env_flag("OTDZEN_SMS_OUTBOUND_ENABLED", default=True)


def twilio_outbound_configured() -> bool:
    return bool(
        twilio_sms_outbound_enabled()
        and twilio_account_sid()
        and twilio_auth_token()
        and (twilio_messaging_service_sid() or twilio_phone_number())
    )


def twilio_voice_enabled() -> bool:
    return _env_flag("TWILIO_VOICE_ENABLED", default=False)


def twilio_voice_outbound_configured() -> bool:
    return bool(twilio_account_sid() and twilio_auth_token() and twilio_voice_number())


def twilio_voice_amd_enabled() -> bool:
    return _env_flag("TWILIO_VOICE_AMD_ENABLED", default=True)


def twilio_voice_amd_async() -> bool:
    return _env_flag("TWILIO_VOICE_AMD_ASYNC", default=True)


def twilio_voice_record_calls() -> bool:
    return _env_flag("OTDZEN_AI_VOICE_RECORD_CALLS", default=False)


def conversation_relay_enabled() -> bool:
    if os.getenv("VOICE_AGENT_ENABLED", "").strip():
        return _env_flag("VOICE_AGENT_ENABLED", default=True)
    return _env_flag("TWILIO_CONVERSATION_RELAY_ENABLED", default=True)


def conversation_relay_tts_provider() -> str:
    return _env_first("VOICE_TTS_PROVIDER", "TWILIO_CONVERSATION_RELAY_TTS_PROVIDER", default="Google")


def conversation_relay_voice_id() -> str:
    provider = conversation_relay_tts_provider()
    default_voice = "Joanna-Generative" if provider.lower() == "amazon" else "en-US-Chirp3-HD-Aoede"
    voice_id = _env_first("VOICE_TTS_VOICE", "TWILIO_CONVERSATION_RELAY_VOICE_ID", default=default_voice)
    return _raw_conversation_relay_voice_id(voice_id)


def conversation_relay_language() -> str:
    return _env_first("VOICE_LANGUAGE", "TWILIO_CONVERSATION_RELAY_LANGUAGE", default="en-US")


def conversation_relay_transcription_provider() -> str:
    return _env_first("VOICE_TRANSCRIPTION_PROVIDER", "TWILIO_CONVERSATION_RELAY_TRANSCRIPTION_PROVIDER", default="Deepgram")


def conversation_relay_speech_model() -> str:
    return _env_first("VOICE_SPEECH_MODEL", "TWILIO_CONVERSATION_RELAY_SPEECH_MODEL", default="nova-3-general")


def conversation_relay_welcome_greeting_interruptible() -> str:
    configured = _env_first(
        "VOICE_WELCOME_GREETING_INTERRUPTIBLE",
        "TWILIO_CONVERSATION_RELAY_WELCOME_GREETING_INTERRUPTIBLE",
        default="none",
    ).lower()
    if configured in {"none", "dtmf", "speech", "any"}:
        return configured
    return "none"


def voice_agent_name() -> str:
    return _normalize_spoken_brand(
        _env_first("OTDZEN_AI_VOICE_ASSISTANT_NAME", "VOICE_AGENT_NAME", default="Ava")
    )


def voice_spoken_brand_name() -> str:
    return _env_first("OTDZEN_AI_VOICE_SPOKEN_BRAND", "VOICE_SPOKEN_BRAND", default="the buying desk")


def _normalize_spoken_brand(text: str) -> str:
    normalized = re.sub(
        r"\bO[\s.]*T[\s.]*D[\s.]*Z[\s.]*E[\s.]*N\b",
        voice_spoken_brand_name(),
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", normalized).strip()


def voice_welcome_greeting() -> str:
    return _normalize_spoken_brand(
        _env_first(
            "VOICE_WELCOME_GREETING",
            default=f"Hi, thanks for calling. This is {voice_agent_name()}. How can I help?",
        )
    )


def voice_say_preview_voice() -> str:
    configured = _env_first("VOICE_SAY_PREVIEW_VOICE", "TWILIO_SAY_PREVIEW_VOICE")
    if configured:
        return configured
    provider = conversation_relay_tts_provider()
    voice_id = conversation_relay_voice_id()
    if provider.lower() == "amazon":
        return _provider_prefixed_say_voice(voice_id or "Joanna-Generative", provider="Amazon")
    return _provider_prefixed_say_voice(voice_id or "en-US-Chirp3-HD-Aoede", provider="Google")


def voice_agent_disclosure() -> str:
    default_disclosure = (
        f"Hi, this is {voice_agent_name()}, an automated buying assistant calling on behalf of a shopper. "
        "I need the best email for your internet sales or quote desk."
    )
    return _normalize_spoken_brand(
        os.getenv("OTDZEN_AI_VOICE_DISCLOSURE", default_disclosure).strip() or default_disclosure
    )


def _append_query(url: str, params: Mapping[str, Any | None]) -> str:
    split = urlsplit(url)
    query_items = parse_qsl(split.query, keep_blank_values=True)
    query_items.extend((key, str(value)) for key, value in params.items() if value is not None and str(value) != "")
    return urlunsplit((split.scheme, split.netloc, split.path, urlencode(query_items), split.fragment))


def twilio_voice_status_callback_url() -> str | None:
    configured = os.getenv("TWILIO_VOICE_STATUS_CALLBACK_URL", "").strip()
    if configured:
        return configured
    base = twilio_webhook_base_url()
    if not base:
        return None
    return f"{base}/twilio/voice/status"


def twilio_voice_amd_callback_url() -> str | None:
    configured = os.getenv("TWILIO_VOICE_AMD_CALLBACK_URL", "").strip()
    if configured:
        return configured
    base = twilio_webhook_base_url()
    if not base:
        return None
    return f"{base}/twilio/voice/amd"


def twilio_voice_twiml_url(*, attempt_id: int | None = None) -> str:
    base = twilio_webhook_base_url()
    if not base:
        raise RuntimeError("TWILIO_WEBHOOK_BASE_URL is required for outbound voice calls")
    return _append_query(f"{base}/twilio/voice/outbound/twiml", {"attempt_id": attempt_id})


def conversation_relay_ws_url(
    *,
    attempt_id: int | None = None,
    call_sid: str | None = None,
    relay_token: str | None = None,
) -> str:
    configured = _env_first("CONVERSATION_RELAY_WSS_URL", "TWILIO_CONVERSATION_RELAY_WS_URL")
    if configured:
        base_url = configured
    else:
        webhook_base = twilio_webhook_base_url() or "https://api.otdzen.app"
        split = urlsplit(webhook_base)
        scheme = "wss" if split.scheme == "https" else "ws"
        base_url = urlunsplit((scheme, split.netloc, "/ws/twilio/conversation-relay", "", ""))
    return _append_query(
        base_url,
        {
            "attempt_id": attempt_id,
            "call_sid": call_sid,
            "relay_token": relay_token,
        },
    )


def _header_value(request: Request, header_name: str) -> str:
    return request.headers.get(header_name, "").split(",")[0].strip()


def public_webhook_url(request: Request) -> str:
    configured_base = twilio_webhook_base_url()
    if configured_base:
        base = configured_base
    else:
        scheme = _header_value(request, "x-forwarded-proto") or request.url.scheme
        host = _header_value(request, "x-forwarded-host") or _header_value(request, "host") or request.url.netloc
        base = f"{scheme}://{host}".rstrip("/")
    query = request.url.query
    return f"{base}{request.url.path}{f'?{query}' if query else ''}"


@lru_cache(maxsize=1)
def _request_validator() -> RequestValidator:
    return RequestValidator(twilio_auth_token())


def validate_webhook_request(request: Request, payload: dict[str, Any]) -> bool:
    if not twilio_validate_signature():
        return True
    signature = request.headers.get("x-twilio-signature", "").strip()
    if not signature or not twilio_auth_token():
        return False
    normalized_payload = {str(key): "" if value is None else str(value) for key, value in payload.items()}
    return _request_validator().validate(public_webhook_url(request), normalized_payload, signature)


def validate_websocket_request(url: str, headers: Mapping[str, str]) -> bool:
    if not twilio_validate_signature():
        return True
    signature = (headers.get("x-twilio-signature") or headers.get("X-Twilio-Signature") or "").strip()
    if not signature or not twilio_auth_token():
        return False
    return _request_validator().validate(url, {}, signature)


def messaging_response_xml(body_text: str | None = None) -> str:
    response = MessagingResponse()
    if body_text:
        response.message(body_text)
    return str(response)


def _raw_conversation_relay_voice_id(voice_id: str) -> str:
    for prefix in ("Google.", "Polly.", "Amazon."):
        if voice_id.startswith(prefix):
            return voice_id[len(prefix) :]
    return voice_id


def _provider_prefixed_say_voice(voice_id: str, *, provider: str) -> str:
    if voice_id.startswith(("Google.", "Polly.")):
        return voice_id
    if provider.lower() == "amazon":
        return f"Polly.{voice_id}"
    return f"Google.{voice_id}"


def _conversation_relay_attributes(*, websocket_url: str, welcome_greeting: str) -> dict[str, str]:
    relay_attributes = {
        "url": websocket_url,
        "welcomeGreeting": welcome_greeting,
        "welcomeGreetingInterruptible": conversation_relay_welcome_greeting_interruptible(),
        "language": conversation_relay_language(),
        "ttsProvider": conversation_relay_tts_provider(),
        "voice": conversation_relay_voice_id(),
        "transcriptionProvider": conversation_relay_transcription_provider(),
        "speechModel": conversation_relay_speech_model(),
        "interruptible": "any",
        "dtmfDetection": "true",
        "preemptible": "true",
    }
    return {key: value for key, value in relay_attributes.items() if value}


def voice_inbound_response_xml() -> str:
    response = VoiceResponse()
    response.say(
        "Thanks for calling. We handle quote coordination by text and email. "
        "Please send a text to this number or try again shortly.",
        voice="alice",
    )
    response.hangup()
    return str(response)


def voice_ai_response_xml(
    *,
    call_sid: str | None = None,
    source: str = "voice-ai",
    relay_token: str | None = None,
) -> str:
    if not conversation_relay_enabled():
        return voice_outbound_fallback_response_xml("The voice assistant is disabled.")

    websocket_url = conversation_relay_ws_url(
        call_sid=call_sid,
        relay_token=relay_token,
    )
    if not websocket_url.lower().startswith("wss://"):
        return voice_outbound_fallback_response_xml("The voice relay is not configured for a secure websocket.")

    response = ET.Element("Response")
    connect = ET.SubElement(response, "Connect", {"action": twilio_voice_ai_action_url()})
    relay = ET.SubElement(
        connect,
        "ConversationRelay",
        _conversation_relay_attributes(websocket_url=websocket_url, welcome_greeting=voice_welcome_greeting()),
    )
    ET.SubElement(relay, "Parameter", {"name": "source", "value": source})
    if call_sid:
        ET.SubElement(relay, "Parameter", {"name": "call_sid", "value": call_sid})
    return ET.tostring(response, encoding="unicode", short_empty_elements=True)


def voice_say_preview_response_xml(
    text: str | None = None,
    *,
    voice: str | None = None,
    language: str | None = None,
) -> str:
    response = VoiceResponse()
    response.say(
        _normalize_spoken_brand(text or f"Hi, this is {voice_agent_name()}, a generative voice preview."),
        voice=voice or voice_say_preview_voice(),
        language=language or conversation_relay_language(),
    )
    return str(response)


def voice_fallback_response_xml() -> str:
    response = VoiceResponse()
    response.say(
        "Sorry, the voice assistant is unable to handle your call right now. Please text this number or try again shortly.",
        voice="alice",
    )
    response.hangup()
    return str(response)


def voice_outbound_fallback_response_xml(reason: str | None = None) -> str:
    response = VoiceResponse()
    message = "Sorry, the automated voice assistant is unable to start right now. Goodbye."
    if reason:
        message = f"{message} {reason}"
    response.say(message)
    response.hangup()
    return str(response)


def voice_hangup_response_xml() -> str:
    response = VoiceResponse()
    response.hangup()
    return str(response)


def voice_outbound_relay_response_xml(
    *,
    attempt_id: int | None = None,
    call_sid: str | None = None,
    relay_token: str | None = None,
) -> str:
    if not conversation_relay_enabled():
        return voice_outbound_fallback_response_xml()

    websocket_url = conversation_relay_ws_url(
        attempt_id=attempt_id,
        call_sid=call_sid,
        relay_token=relay_token,
    )
    if not websocket_url.lower().startswith("wss://"):
        return voice_outbound_fallback_response_xml("The voice relay is not configured for a secure websocket.")

    response = ET.Element("Response")
    connect = ET.SubElement(response, "Connect", {"action": twilio_voice_outbound_action_url(attempt_id=attempt_id)})
    relay = ET.SubElement(
        connect,
        "ConversationRelay",
        _conversation_relay_attributes(websocket_url=websocket_url, welcome_greeting=voice_agent_disclosure()),
    )
    if attempt_id is not None:
        ET.SubElement(relay, "Parameter", {"name": "attempt_id", "value": str(attempt_id)})
    if call_sid:
        ET.SubElement(relay, "Parameter", {"name": "call_sid", "value": call_sid})
    return ET.tostring(response, encoding="unicode", short_empty_elements=True)


def twilio_voice_ai_action_url() -> str:
    base = twilio_webhook_base_url()
    if not base:
        return "/voice/conversation-relay/action"
    return f"{base}/voice/conversation-relay/action"


def twilio_voice_outbound_action_url(*, attempt_id: int | None = None) -> str:
    base = twilio_webhook_base_url()
    if not base:
        return "/twilio/voice/outbound/action"
    return _append_query(f"{base}/twilio/voice/outbound/action", {"attempt_id": attempt_id})


def sms_status_callback_url() -> str | None:
    base = twilio_webhook_base_url()
    if not base:
        return None
    return f"{base}/twilio/sms/status"


@lru_cache(maxsize=1)
def _twilio_client() -> Client:
    return Client(twilio_account_sid(), twilio_auth_token())


@dataclass(frozen=True)
class TwilioSmsSendResult:
    provider: str
    provider_message_id: str
    request_payload: dict[str, Any]
    response_payload: dict[str, Any]
    status_code: int
    to_address: str
    from_address: str | None
    messaging_service_sid: str | None


@dataclass(frozen=True)
class TwilioVoiceCallResult:
    provider: str
    provider_call_id: str
    request_payload: dict[str, Any]
    response_payload: dict[str, Any]
    status_code: int
    to_address: str
    from_address: str


def send_outbound_sms(*, to_number: str, body_text: str, status_callback_url: str | None = None) -> TwilioSmsSendResult:
    if not twilio_outbound_configured():
        raise RuntimeError("Twilio SMS is not configured")

    request_payload: dict[str, Any] = {
        "to": to_number,
        "body": body_text,
    }
    if status_callback_url:
        request_payload["status_callback"] = status_callback_url

    messaging_service_sid = twilio_messaging_service_sid() or None
    if messaging_service_sid:
        request_payload["messaging_service_sid"] = messaging_service_sid
    else:
        from_number = twilio_phone_number()
        if not from_number:
            raise RuntimeError("Twilio phone number is not configured")
        request_payload["from_"] = from_number

    message = _twilio_client().messages.create(**request_payload)
    response_payload = {
        "sid": message.sid,
        "status": message.status,
        "to": message.to,
        "from": message.from_,
        "messaging_service_sid": message.messaging_service_sid,
        "error_code": message.error_code,
        "error_message": message.error_message,
    }
    return TwilioSmsSendResult(
        provider="twilio_sms",
        provider_message_id=message.sid,
        request_payload={
            "to": to_number,
            "body": body_text,
            "status_callback": status_callback_url,
            "messaging_service_sid": messaging_service_sid,
            "from": None if messaging_service_sid else twilio_phone_number(),
        },
        response_payload=response_payload,
        status_code=201,
        to_address=message.to or to_number,
        from_address=message.from_,
        messaging_service_sid=message.messaging_service_sid,
    )


def send_outbound_voice_call(*, to_number: str, attempt_id: int) -> TwilioVoiceCallResult:
    if not twilio_voice_outbound_configured():
        raise RuntimeError("Twilio voice is not configured")

    from_number = twilio_voice_number()
    status_callback_url = twilio_voice_status_callback_url()
    amd_callback_url = twilio_voice_amd_callback_url()
    request_payload: dict[str, Any] = {
        "to": to_number,
        "from_": from_number,
        "url": twilio_voice_twiml_url(attempt_id=attempt_id),
        "method": "POST",
        "fallback_url": f"{twilio_webhook_base_url()}/twilio/voice/fallback" if twilio_webhook_base_url() else None,
        "fallback_method": "POST",
        "status_callback": status_callback_url,
        "status_callback_method": "POST",
        "status_callback_event": ["initiated", "ringing", "answered", "completed"],
        "record": twilio_voice_record_calls(),
    }
    request_payload = {key: value for key, value in request_payload.items() if value is not None}

    if twilio_voice_amd_enabled():
        request_payload["machine_detection"] = "Enable"
        request_payload["async_amd"] = "true" if twilio_voice_amd_async() else "false"
        if amd_callback_url:
            request_payload["async_amd_status_callback"] = amd_callback_url
            request_payload["async_amd_status_callback_method"] = "POST"

    call = _twilio_client().calls.create(**request_payload)
    response_payload = {
        "sid": getattr(call, "sid", None),
        "status": getattr(call, "status", None),
        "to": getattr(call, "to", None),
        "from": getattr(call, "from_", None),
        "direction": getattr(call, "direction", None),
    }
    return TwilioVoiceCallResult(
        provider="twilio_voice",
        provider_call_id=getattr(call, "sid", None) or "",
        request_payload={
            **request_payload,
            "from": request_payload.get("from_"),
        },
        response_payload=response_payload,
        status_code=201,
        to_address=getattr(call, "to", None) or to_number,
        from_address=getattr(call, "from_", None) or from_number,
    )


def cancel_outbound_voice_call(*, call_sid: str) -> dict[str, Any]:
    if not twilio_voice_outbound_configured():
        raise RuntimeError("Twilio voice is not configured")
    call = _twilio_client().calls(call_sid).update(status="completed")
    return {
        "sid": getattr(call, "sid", call_sid),
        "status": getattr(call, "status", "completed"),
    }
