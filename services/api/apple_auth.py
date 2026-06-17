from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import textwrap
from pathlib import Path
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import AuthIdentity, Buyer
from services.api.buyer_accounts import normalize_buyer_email
from services.api.google_auth import (
    DEV_DEFAULT_SESSION_SECRET,
    session_cookie_domain,
)
from services.api.oidc import (
    OIDCAuthenticationError,
    OIDCConfigurationError,
    _decode_jwt,
    _fetch_json,
    _normalized_token_type,
    _post_form_json,
    _select_jwk,
    _validate_id_token_type,
    _verify_signature,
)
from services.billing.membership import default_buyer_membership_tier, normalize_membership_tier


APPLE_PROVIDER = "apple"
APPLE_DEFAULT_ISSUER = "https://appleid.apple.com"
APPLE_DEFAULT_AUTH_URL = "https://appleid.apple.com/auth/authorize"
APPLE_DEFAULT_TOKEN_URL = "https://appleid.apple.com/auth/token"
APPLE_DEFAULT_JWKS_URL = "https://appleid.apple.com/auth/keys"
APPLE_SCOPE = "name email"
APPLE_OAUTH_COOKIE = "otdzen_apple_oauth"
APPLE_OAUTH_STATE_MAX_AGE_SECONDS = 10 * 60
APPLE_CLIENT_SECRET_MAX_AGE_SECONDS = 60 * 60 * 24 * 180
_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 60 * 60
_ALLOWED_ID_TOKEN_ALGORITHMS = {"RS256", "RS384", "RS512"}


@dataclass(frozen=True)
class AppleOAuthState:
    state: str
    nonce: str


@dataclass(frozen=True)
class AppleLoginResult:
    buyer: Buyer
    identity: AuthIdentity
    claims: dict[str, Any]
    created_buyer: bool
    created_identity: bool
    linked_existing_buyer: bool


def reset_apple_auth_caches() -> None:
    _JWKS_CACHE.clear()


def apple_team_id() -> str:
    return os.getenv("APPLE_TEAM_ID", "").strip()


def apple_client_id() -> str:
    return os.getenv("APPLE_CLIENT_ID", "").strip()


def apple_key_id() -> str:
    return os.getenv("APPLE_KEY_ID", "").strip()


def apple_private_key() -> str:
    configured = _clean_env_secret(os.getenv("APPLE_PRIVATE_KEY", ""), key_name="APPLE_PRIVATE_KEY")
    if configured:
        path_value = _read_private_key_file(configured)
        return path_value or _normalize_private_key_text(configured)

    file_path = _clean_env_secret(os.getenv("APPLE_PRIVATE_KEY_FILE", ""), key_name="APPLE_PRIVATE_KEY_FILE")
    if file_path:
        return _read_private_key_file(file_path) or _normalize_private_key_text(file_path)

    encoded = _clean_env_secret(os.getenv("APPLE_PRIVATE_KEY_BASE64", ""), key_name="APPLE_PRIVATE_KEY_BASE64")
    if encoded:
        try:
            return _normalize_private_key_text(base64.b64decode(encoded).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise OIDCConfigurationError("APPLE_PRIVATE_KEY_BASE64 is malformed") from exc
    return ""


def _clean_env_secret(value: str | None, *, key_name: str) -> str:
    configured = (value or "").strip()
    if configured.startswith(f"{key_name}="):
        configured = configured.split("=", 1)[1].strip()
    if configured.startswith('"') and configured.endswith('"'):
        configured = configured[1:-1]
    if configured.startswith("'") and configured.endswith("'"):
        configured = configured[1:-1]
    return configured


def _read_private_key_file(value: str) -> str | None:
    if "-----BEGIN" in value:
        return None
    candidate = Path(value)
    if not candidate.is_absolute():
        return None
    try:
        if not candidate.is_file():
            return None
        return _normalize_private_key_text(candidate.read_text(encoding="utf-8"))
    except OSError as exc:
        raise OIDCConfigurationError("APPLE_PRIVATE_KEY_FILE could not be read") from exc


def _normalize_private_key_text(value: str) -> str:
    normalized = value.strip().replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r\n", "\n")
    for header, footer in (
        ("-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----"),
        ("-----BEGIN EC PRIVATE KEY-----", "-----END EC PRIVATE KEY-----"),
    ):
        if header in normalized and footer in normalized:
            before, _, after_header = normalized.partition(header)
            body, _, after_footer = after_header.partition(footer)
            body = "".join(body.split())
            if body:
                wrapped_body = "\n".join(textwrap.wrap(body, width=64))
                return f"{header}\n{wrapped_body}\n{footer}\n"
    return normalized


def apple_redirect_uri() -> str:
    configured = os.getenv("APPLE_REDIRECT_URI", "").strip()
    if configured:
        return configured
    return "https://api.otdzen.app/api/auth/apple/callback"


def apple_issuer() -> str:
    return (os.getenv("APPLE_ISSUER", "").strip() or APPLE_DEFAULT_ISSUER).rstrip("/")


def apple_auth_url() -> str:
    return os.getenv("APPLE_AUTH_URL", "").strip() or APPLE_DEFAULT_AUTH_URL


def apple_token_url() -> str:
    return os.getenv("APPLE_TOKEN_URL", "").strip() or APPLE_DEFAULT_TOKEN_URL


def _is_production() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("NODE_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in {"prod", "production"} or bool(os.getenv("RENDER"))


def _session_secret() -> str:
    configured = os.getenv("OTDZEN_BUYER_SESSION_SECRET", "").strip() or os.getenv("SESSION_COOKIE_SECRET", "").strip()
    if configured:
        return configured
    if _is_production():
        raise OIDCConfigurationError("OTDZEN_BUYER_SESSION_SECRET is required in production")
    return DEV_DEFAULT_SESSION_SECRET


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode((value + "=" * (-len(value) % 4)).encode("ascii"))


def _sign_payload(payload: str) -> str:
    digest = hmac.new(_session_secret().encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest()
    return _b64url_encode(digest)


def _signed_json_token(payload: dict[str, Any]) -> str:
    encoded = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{encoded}.{_sign_payload(encoded)}"


def _read_signed_json_token(token: str) -> dict[str, Any] | None:
    payload, separator, supplied_signature = token.partition(".")
    if not payload or separator != "." or not supplied_signature:
        return None
    expected_signature = _sign_payload(payload)
    if not hmac.compare_digest(expected_signature, supplied_signature):
        return None
    try:
        decoded = json.loads(_b64url_decode(payload).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return decoded if isinstance(decoded, dict) else None


def create_apple_oauth_state() -> tuple[AppleOAuthState, str]:
    state = AppleOAuthState(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
    )
    now = int(time.time())
    cookie_value = _signed_json_token(
        {
            "state": state.state,
            "nonce": state.nonce,
            "iat": now,
            "exp": now + APPLE_OAUTH_STATE_MAX_AGE_SECONDS,
        }
    )
    return state, cookie_value


def read_apple_oauth_state(token: str | None) -> AppleOAuthState | None:
    payload = _read_signed_json_token(token or "")
    if not payload:
        return None
    try:
        expires_at = int(payload.get("exp"))
    except (TypeError, ValueError):
        return None
    if expires_at <= int(time.time()):
        return None
    state = str(payload.get("state") or "")
    nonce = str(payload.get("nonce") or "")
    if not state or not nonce:
        return None
    return AppleOAuthState(state=state, nonce=nonce)


def set_apple_oauth_state_cookie(response, cookie_value: str) -> None:
    response.set_cookie(
        key=APPLE_OAUTH_COOKIE,
        value=cookie_value,
        max_age=APPLE_OAUTH_STATE_MAX_AGE_SECONDS,
        path="/api/auth/apple",
        domain=session_cookie_domain(),
        secure=True,
        httponly=True,
        # Apple returns with response_mode=form_post, so Safari must send this
        # temporary state cookie on a cross-site POST from appleid.apple.com.
        samesite="none",
    )


def clear_apple_oauth_state_cookie(response) -> None:
    response.delete_cookie(
        key=APPLE_OAUTH_COOKIE,
        path="/api/auth/apple",
        domain=session_cookie_domain(),
        secure=True,
        httponly=True,
        samesite="none",
    )


def build_apple_authorization_url(state: AppleOAuthState) -> str:
    client_id = apple_client_id()
    if not client_id:
        raise OIDCConfigurationError("APPLE_CLIENT_ID is required")
    params = {
        "response_type": "code id_token",
        "response_mode": "form_post",
        "client_id": client_id,
        "redirect_uri": apple_redirect_uri(),
        "scope": APPLE_SCOPE,
        "state": state.state,
        "nonce": state.nonce,
    }
    return f"{apple_auth_url()}?{urlencode(params, quote_via=quote)}"


def _load_apple_private_key() -> ec.EllipticCurvePrivateKey:
    private_key_text = apple_private_key()
    if not private_key_text:
        raise OIDCConfigurationError("APPLE_PRIVATE_KEY is required")
    try:
        private_key = serialization.load_pem_private_key(private_key_text.encode("utf-8"), password=None)
    except (TypeError, ValueError) as exc:
        raise OIDCConfigurationError("APPLE_PRIVATE_KEY is malformed") from exc
    if not isinstance(private_key, ec.EllipticCurvePrivateKey):
        raise OIDCConfigurationError("APPLE_PRIVATE_KEY must be an EC private key")
    return private_key


def build_apple_client_secret() -> str:
    team_id = apple_team_id()
    client_id = apple_client_id()
    key_id = apple_key_id()
    if not team_id:
        raise OIDCConfigurationError("APPLE_TEAM_ID is required")
    if not client_id:
        raise OIDCConfigurationError("APPLE_CLIENT_ID is required")
    if not key_id:
        raise OIDCConfigurationError("APPLE_KEY_ID is required")

    now = int(time.time())
    try:
        configured_max_age = int(
            os.getenv("APPLE_CLIENT_SECRET_TTL_SECONDS", str(APPLE_CLIENT_SECRET_MAX_AGE_SECONDS))
        )
    except ValueError as exc:
        raise OIDCConfigurationError("APPLE_CLIENT_SECRET_TTL_SECONDS must be an integer") from exc
    max_age = min(configured_max_age, APPLE_CLIENT_SECRET_MAX_AGE_SECONDS)
    header = {"alg": "ES256", "kid": key_id, "typ": "JWT"}
    claims = {
        "iss": team_id,
        "iat": now,
        "exp": now + max_age,
        "aud": apple_issuer(),
        "sub": client_id,
    }
    encoded_header = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_claims = _b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
    der_signature = _load_apple_private_key().sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = utils.decode_dss_signature(der_signature)
    raw_signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{encoded_header}.{encoded_claims}.{_b64url_encode(raw_signature)}"


async def exchange_apple_authorization_code(*, code: str) -> dict[str, Any]:
    client_id = apple_client_id()
    if not client_id:
        raise OIDCConfigurationError("APPLE_CLIENT_ID is required")
    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": build_apple_client_secret(),
        "code": code,
        "redirect_uri": apple_redirect_uri(),
    }
    try:
        return await asyncio.to_thread(_post_form_json, apple_token_url(), form)
    except HTTPError as exc:
        raise OIDCAuthenticationError(_apple_token_error_detail(exc)) from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise OIDCAuthenticationError("Apple token exchange failed") from exc


def _apple_token_error_detail(exc: HTTPError) -> str:
    try:
        raw_body = exc.read().decode("utf-8")
        payload = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError):
        payload = {}
    error = str(payload.get("error") or "").strip()
    description = str(payload.get("error_description") or "").strip()
    safe_parts = [part[:160] for part in (error, description) if part]
    if safe_parts:
        return f"Apple token exchange failed: {' - '.join(safe_parts)}"
    return "Apple token exchange failed"


async def _to_thread_fetch_json(url: str) -> dict[str, Any]:
    return await asyncio.to_thread(_fetch_json, url)


async def apple_jwks() -> dict[str, Any]:
    static_jwks = os.getenv("APPLE_JWKS_JSON", "").strip()
    if static_jwks:
        try:
            payload = json.loads(static_jwks)
        except ValueError as exc:
            raise OIDCConfigurationError("APPLE_JWKS_JSON is malformed") from exc
        if not isinstance(payload, dict):
            raise OIDCConfigurationError("APPLE_JWKS_JSON must be a JSON object")
        return payload

    jwks_url = os.getenv("APPLE_JWKS_URL", "").strip() or APPLE_DEFAULT_JWKS_URL
    now = time.time()
    cached = _JWKS_CACHE.get(jwks_url)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]
    payload = await _to_thread_fetch_json(jwks_url)
    _JWKS_CACHE[jwks_url] = (now, payload)
    return payload


def _audience_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _truthy_claim(value: Any) -> bool:
    return value is True or str(value).strip().lower() == "true"


def _validate_apple_claims(claims: dict[str, Any], *, nonce: str) -> None:
    issuer = str(claims.get("iss") or "").rstrip("/")
    if issuer != apple_issuer():
        raise OIDCAuthenticationError("Apple ID token issuer is invalid")
    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise OIDCAuthenticationError("Apple ID token subject is missing")
    if apple_client_id() not in _audience_values(claims.get("aud")):
        raise OIDCAuthenticationError("Apple ID token audience is invalid")
    try:
        expires_at = int(claims["exp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OIDCAuthenticationError("Apple ID token expiration is missing") from exc
    if expires_at <= int(time.time()):
        raise OIDCAuthenticationError("Apple ID token is expired")
    if str(claims.get("nonce") or "") != nonce:
        raise OIDCAuthenticationError("Apple ID token nonce is invalid")


async def validate_apple_id_token(token: str, *, nonce: str) -> dict[str, Any]:
    header, claims, signing_input, signature = _decode_jwt(token)
    alg = str(header.get("alg") or "").upper()
    if alg not in _ALLOWED_ID_TOKEN_ALGORITHMS:
        raise OIDCAuthenticationError("Apple ID token signing algorithm is not allowed")
    jwk = _select_jwk(await apple_jwks(), header, alg)
    _verify_signature(jwk=jwk, alg=alg, signing_input=signing_input, signature=signature)
    _validate_id_token_type(header, claims)
    _validate_apple_claims(claims, nonce=nonce)
    return claims


def parse_apple_user_profile(user_json: str | None) -> dict[str, Any]:
    if not user_json:
        return {}
    try:
        payload = json.loads(user_json)
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}
    profile: dict[str, Any] = {}
    email = normalize_buyer_email(str(payload.get("email") or ""))
    if email:
        profile["email"] = email
    raw_name = payload.get("name")
    if isinstance(raw_name, dict):
        first = str(raw_name.get("firstName") or "").strip()
        last = str(raw_name.get("lastName") or "").strip()
        full_name = " ".join(part for part in [first, last] if part).strip()
        if full_name:
            profile["name"] = full_name[:255]
    return profile


def _claim_email(claims: dict[str, Any], user_profile: dict[str, Any]) -> str:
    return normalize_buyer_email(str(claims.get("email") or user_profile.get("email") or ""))


def _claim_email_verified(claims: dict[str, Any]) -> bool:
    return _truthy_claim(claims.get("email_verified"))


def _is_private_relay_email(email: str, claims: dict[str, Any]) -> bool:
    return _truthy_claim(claims.get("is_private_email")) or email.endswith("@privaterelay.appleid.com")


def _claim_name(claims: dict[str, Any], user_profile: dict[str, Any]) -> str:
    profile_name = str(user_profile.get("name") or "").strip()
    if profile_name:
        return profile_name[:255]
    claim_name = str(claims.get("name") or "").strip()
    if claim_name:
        return claim_name[:255]
    email = str(claims.get("email") or "").strip()
    return email[:255] if email else "OTDZEN Buyer"


def _has_apple_name(claims: dict[str, Any], user_profile: dict[str, Any]) -> bool:
    return bool(str(user_profile.get("name") or "").strip() or str(claims.get("name") or "").strip())


def _sanitized_profile(
    claims: dict[str, Any],
    *,
    email: str,
    email_verified: bool,
    is_private_email: bool,
    name: str,
) -> dict[str, Any]:
    return {
        "provider": APPLE_PROVIDER,
        "issuer": str(claims.get("iss") or "").rstrip("/"),
        "subject": str(claims.get("sub") or "").strip(),
        "email": email,
        "email_verified": email_verified,
        "is_private_email": is_private_email,
        "name": name,
    }


async def _existing_provider_identity_for_buyer(
    db: AsyncSession,
    *,
    buyer_id: int,
    subject: str,
) -> AuthIdentity | None:
    result = await db.execute(
        select(AuthIdentity).where(
            AuthIdentity.buyer_id == buyer_id,
            AuthIdentity.provider == APPLE_PROVIDER,
            AuthIdentity.subject != subject,
        )
    )
    return result.scalar_one_or_none()


async def upsert_apple_identity(
    db: AsyncSession,
    claims: dict[str, Any],
    *,
    user_profile: dict[str, Any] | None = None,
) -> AppleLoginResult:
    profile = user_profile or {}
    issuer = str(claims.get("iss") or "").rstrip("/")
    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise OIDCAuthenticationError("Apple ID token subject is missing")

    result = await db.execute(
        select(AuthIdentity).where(
            AuthIdentity.provider == APPLE_PROVIDER,
            or_(AuthIdentity.subject == subject, AuthIdentity.provider_subject == subject),
        )
    )
    identity = result.scalar_one_or_none()

    created_buyer = False
    created_identity = identity is None
    linked_existing_buyer = False
    email = _claim_email(claims, profile)
    email_verified = _claim_email_verified(claims)
    is_private_email = _is_private_relay_email(email, claims)
    has_apple_name = _has_apple_name(claims, profile)
    name = _claim_name(claims, profile)
    now = utc_now()

    if identity is not None:
        identity.provider_subject = identity.provider_subject or subject
        buyer = await db.get(Buyer, identity.buyer_id)
        if buyer is None or not buyer.active:
            raise OIDCAuthenticationError("Apple identity is not linked to an active buyer")
        previous_identity_email = normalize_buyer_email(identity.email or "")
        previous_identity_name = (identity.name or "").strip()
        if not has_apple_name and previous_identity_name:
            name = previous_identity_name
    else:
        previous_identity_email = ""
        previous_identity_name = ""
        buyer = None
        if email:
            existing_email_result = await db.execute(select(Buyer).where(Buyer.email == email))
            existing_email_buyer = existing_email_result.scalar_one_or_none()
            if existing_email_buyer is not None and not existing_email_buyer.active:
                raise OIDCAuthenticationError("Apple email is linked to an inactive buyer")
            if existing_email_buyer is not None and is_private_email:
                raise OIDCAuthenticationError("Apple private relay email requires manual account linking")
            if existing_email_buyer is not None and email_verified:
                conflicting_identity = await _existing_provider_identity_for_buyer(
                    db,
                    buyer_id=existing_email_buyer.id,
                    subject=subject,
                )
                if conflicting_identity is not None:
                    raise OIDCAuthenticationError("Apple identity conflicts with an existing buyer identity")
                buyer = existing_email_buyer
                linked_existing_buyer = True
            elif existing_email_buyer is not None:
                raise OIDCAuthenticationError("Apple email must be verified before linking an existing buyer")

        if buyer is None:
            if not email:
                raise OIDCAuthenticationError("Apple ID token email is missing")
            buyer = Buyer(
                email=email,
                legal_name=name,
                home_state=None,
                password_hash=None,
                active=True,
                account_status="active",
                subscription_tier=normalize_membership_tier(None, default=default_buyer_membership_tier()),
                last_login_at=now,
            )
            db.add(buyer)
            await db.flush()
            created_buyer = True

        identity = AuthIdentity(
            buyer_id=buyer.id,
            provider=APPLE_PROVIDER,
            issuer=issuer,
            subject=subject,
            provider_subject=subject,
        )
        db.add(identity)

    sanitized_profile = _sanitized_profile(
        claims,
        email=email,
        email_verified=email_verified,
        is_private_email=is_private_email,
        name=name,
    )
    identity.email = email or identity.email
    identity.email_verified = email_verified
    identity.name = name if has_apple_name or not identity.name else identity.name
    identity.picture_url = None
    identity.raw_profile_json = sanitized_profile
    identity.updated_at = now
    identity.last_login_at = now

    if email and email_verified:
        current_buyer_email = normalize_buyer_email(buyer.email or "")
        email_belongs_to_apple_identity = previous_identity_email and current_buyer_email == previous_identity_email
        email_unchanged = current_buyer_email == email
        if not current_buyer_email or email_unchanged or email_belongs_to_apple_identity:
            other_buyer_result = await db.execute(select(Buyer).where(Buyer.email == email, Buyer.id != buyer.id))
            if other_buyer_result.scalar_one_or_none() is None:
                buyer.email = email

    current_buyer_name = (buyer.legal_name or "").strip()
    if has_apple_name and name and (
        not current_buyer_name or (previous_identity_name and current_buyer_name == previous_identity_name)
    ):
        buyer.legal_name = name
    buyer.last_login_at = now

    await db.flush()
    return AppleLoginResult(
        buyer=buyer,
        identity=identity,
        claims=claims,
        created_buyer=created_buyer,
        created_identity=created_identity,
        linked_existing_buyer=linked_existing_buyer,
    )


async def authenticate_apple_callback(
    db: AsyncSession,
    *,
    code: str,
    state: AppleOAuthState,
    posted_id_token: str | None = None,
    user_profile: dict[str, Any] | None = None,
) -> AppleLoginResult:
    token_response = await exchange_apple_authorization_code(code=code)
    token_type = _normalized_token_type(token_response.get("token_type"))
    if token_type and token_type != "bearer":
        raise OIDCAuthenticationError("Apple token response token_type must be Bearer")
    id_token = str(token_response.get("id_token") or posted_id_token or "").strip()
    if not id_token:
        raise OIDCAuthenticationError("Apple token response did not include an id_token")
    claims = await validate_apple_id_token(id_token, nonce=state.nonce)
    return await upsert_apple_identity(db, claims, user_profile=user_profile)
