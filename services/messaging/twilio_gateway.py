from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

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


def twilio_account_sid() -> str:
    return os.getenv("TWILIO_ACCOUNT_SID", "").strip()


def twilio_auth_token() -> str:
    return os.getenv("TWILIO_AUTH_TOKEN", "").strip()


def twilio_phone_number() -> str:
    return os.getenv("TWILIO_PHONE_NUMBER", "").strip()


def twilio_messaging_service_sid() -> str:
    return os.getenv("TWILIO_MESSAGING_SERVICE_SID", "").strip()


def twilio_webhook_base_url() -> str:
    return os.getenv("TWILIO_WEBHOOK_BASE_URL", "").strip().rstrip("/")


def twilio_validate_signature() -> bool:
    return _env_flag("TWILIO_VALIDATE_SIGNATURE", default=True)


def twilio_outbound_configured() -> bool:
    return bool(twilio_account_sid() and twilio_auth_token() and (twilio_messaging_service_sid() or twilio_phone_number()))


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


def messaging_response_xml(body_text: str | None = None) -> str:
    response = MessagingResponse()
    if body_text:
        response.message(body_text)
    return str(response)


def voice_inbound_response_xml() -> str:
    response = VoiceResponse()
    response.say(
        "Thanks for calling OTDZEN. We handle quote coordination by text and email. "
        "Please send a text to this number or try again shortly.",
        voice="alice",
    )
    response.hangup()
    return str(response)


def voice_fallback_response_xml() -> str:
    response = VoiceResponse()
    response.say(
        "Sorry, OTDZEN is unable to handle your call right now. Please text this number or email quotes at otdzen dot com.",
        voice="alice",
    )
    response.hangup()
    return str(response)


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
