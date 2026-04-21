from __future__ import annotations

from fastapi import Request


SMS_OPT_IN_TEXT = (
    "By checking this box, I agree to receive recurring text messages from OTDZEN about my active vehicle quote request. "
    "Message frequency varies. Message and data rates may apply. Reply HELP for help and STOP to cancel. "
    "Consent is not a condition of purchase. See Privacy Policy and Terms and Conditions."
)
SMS_OPT_IN_TEXT_VERSION = "buyer-sms-active-request-v1-2026-04-21"


def client_ip_from_request(request: Request | None) -> str | None:
    if request is None:
        return None

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()[:128] or None

    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()[:128] or None

    return request.client.host[:128] if request.client and request.client.host else None


def user_agent_from_request(request: Request | None) -> str | None:
    if request is None:
        return None

    user_agent = request.headers.get("user-agent")
    return user_agent.strip()[:512] if user_agent else None


def sanitize_source_path(value: str | None) -> str | None:
    if not value:
        return None

    stripped = value.strip()
    if not stripped:
        return None

    if stripped.startswith(("http://", "https://")):
        return stripped[:512]

    if stripped.startswith("/"):
        return stripped[:512]

    return None
