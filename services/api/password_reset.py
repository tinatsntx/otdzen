from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from typing import Any

from packages.db.models import Buyer
from services.messaging.adapter import email_adapter
from services.messaging.email_renderer import render_freeform_html_fallback


logger = logging.getLogger("otdzen.api")

PASSWORD_RESET_PURPOSE = "buyer-password-reset"
PASSWORD_RESET_TOKEN_TTL_SECONDS = 60 * 60
_DEV_DEFAULT_RESET_SECRET = "otdzen-local-password-reset-secret"


def _is_production() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("NODE_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in {"prod", "production"} or bool(os.getenv("RENDER"))


def _reset_signing_key() -> bytes:
    configured = (
        os.getenv("OTDZEN_PASSWORD_RESET_SECRET", "").strip()
        or os.getenv("OTDZEN_BUYER_SESSION_SECRET", "").strip()
        or os.getenv("SESSION_COOKIE_SECRET", "").strip()
    )
    if not configured:
        if _is_production():
            raise RuntimeError(
                "OTDZEN_PASSWORD_RESET_SECRET or OTDZEN_BUYER_SESSION_SECRET is required in production"
            )
        configured = _DEV_DEFAULT_RESET_SECRET
    return hashlib.sha256(f"{configured}|{PASSWORD_RESET_PURPOSE}".encode("utf-8")).digest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode((value + "=" * (-len(value) % 4)).encode("ascii"))


def _sign(payload: str) -> str:
    digest = hmac.new(_reset_signing_key(), payload.encode("ascii"), hashlib.sha256).digest()
    return _b64url_encode(digest)


def _password_fingerprint(buyer: Buyer) -> str:
    return hashlib.sha256((buyer.password_hash or "").encode("utf-8")).hexdigest()[:24]


def create_password_reset_token(
    buyer: Buyer,
    *,
    now: int | None = None,
    ttl_seconds: int = PASSWORD_RESET_TOKEN_TTL_SECONDS,
) -> str:
    issued_at = int(time.time()) if now is None else now
    payload = {
        "purpose": PASSWORD_RESET_PURPOSE,
        "id": buyer.id,
        "email": (buyer.email or "").strip().lower(),
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
        "ph": _password_fingerprint(buyer),
        "sv": int(buyer.session_version or 1),
    }
    encoded = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{encoded}.{_sign(encoded)}"


def read_password_reset_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    encoded, separator, supplied_signature = token.partition(".")
    if not encoded or separator != "." or not supplied_signature:
        return None
    if not hmac.compare_digest(_sign(encoded), supplied_signature):
        return None
    try:
        decoded = json.loads(_b64url_decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(decoded, dict) or decoded.get("purpose") != PASSWORD_RESET_PURPOSE:
        return None
    try:
        expires_at = int(decoded.get("exp"))
        buyer_id = int(decoded.get("id"))
    except (TypeError, ValueError):
        return None
    if buyer_id <= 0 or expires_at <= int(time.time()):
        return None
    return decoded


def password_reset_token_matches_buyer(payload: dict[str, Any], buyer: Buyer) -> bool:
    return (
        int(payload.get("id") or 0) == int(buyer.id)
        and str(payload.get("email") or "") == (buyer.email or "").strip().lower()
        and str(payload.get("ph") or "") == _password_fingerprint(buyer)
        and int(payload.get("sv") or 0) == int(buyer.session_version or 1)
    )


def password_reset_url(token: str) -> str:
    from services.api.google_auth import frontend_url

    return f"{frontend_url()}/auth/reset?token={token}"


async def send_password_reset_email(buyer: Buyer, token: str) -> bool:
    if not email_adapter.is_configured():
        logger.warning(
            "Password reset email skipped for buyer_id=%s: outbound email is not configured",
            buyer.id,
        )
        return False

    reset_url = password_reset_url(token)
    subject = "Reset your OTDZEN password"
    body_text = "\n".join(
        [
            f"Hi {buyer.legal_name or 'there'},",
            "",
            "We received a request to reset the password on your OTDZEN buyer account.",
            "",
            f"Reset your password: {reset_url}",
            "",
            "This link expires in 60 minutes and works once. If you did not request a reset, you can ignore this email; your password will stay the same.",
            "",
            "- The OTDZEN Buying Desk",
        ]
    )
    body_html = render_freeform_html_fallback(
        subject=subject,
        body_text=body_text,
        chrome_variant="initial",
    )
    try:
        await email_adapter.send_simple_email(
            to_address=buyer.email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            headers={
                "X-OTDZEN-Notification": "buyer-password-reset",
                "X-OTDZEN-Buyer-ID": str(buyer.id),
            },
        )
    except Exception:
        logger.exception("Password reset email delivery failed for buyer_id=%s", buyer.id)
        return False
    return True
