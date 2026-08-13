from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from fastapi import HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import AuthIdentity, Buyer
from services.api.buyer_accounts import normalize_buyer_email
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


GOOGLE_PROVIDER = "google"
GOOGLE_DEFAULT_ISSUER = "https://accounts.google.com"
GOOGLE_SCOPE = "openid email profile"
BUYER_SESSION_COOKIE = "otdzen_buyer_session"
GOOGLE_OAUTH_COOKIE = "otdzen_google_oauth"
BUYER_SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14
GOOGLE_OAUTH_STATE_MAX_AGE_SECONDS = 10 * 60
DEV_DEFAULT_SESSION_SECRET = "otdzen-local-buyer-secret"
_DISCOVERY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 60 * 60
_ALLOWED_ALGORITHMS = {"RS256", "RS384", "RS512"}


@dataclass(frozen=True)
class GoogleOAuthState:
    state: str
    nonce: str
    code_verifier: str


@dataclass(frozen=True)
class GoogleLoginResult:
    buyer: Buyer
    identity: AuthIdentity
    claims: dict[str, Any]
    created_buyer: bool
    created_identity: bool
    linked_existing_buyer: bool


def reset_google_auth_caches() -> None:
    _DISCOVERY_CACHE.clear()
    _JWKS_CACHE.clear()


def google_client_id() -> str:
    return os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()


def google_client_secret() -> str:
    return os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()


def google_redirect_uri(request: Request | None = None) -> str:
    configured = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
    if configured:
        return configured
    if request is not None:
        return str(request.url_for("google_oauth_callback"))
    raise OIDCConfigurationError("GOOGLE_OAUTH_REDIRECT_URI is required")


def google_issuer() -> str:
    return (os.getenv("GOOGLE_OIDC_ISSUER", "").strip() or GOOGLE_DEFAULT_ISSUER).rstrip("/")


def frontend_url() -> str:
    return (
        os.getenv("FRONTEND_URL", "").strip()
        or os.getenv("OTDZEN_APP_URL", "").strip()
        or os.getenv("APP_BASE_URL", "").strip()
        or "https://otdzen.app"
    ).rstrip("/")


def session_cookie_domain() -> str | None:
    configured = os.getenv("SESSION_COOKIE_DOMAIN", "").strip()
    return configured or None


def auth_allowed_origins() -> set[str]:
    raw = os.getenv("AUTH_ALLOWED_ORIGINS", "").strip() or os.getenv("OTDZEN_ALLOWED_ORIGINS", "").strip()
    origins = {item.strip().rstrip("/") for item in raw.split(",") if item.strip()}
    origins.add(frontend_url())
    return origins


def assert_auth_origin_allowed(request: Request) -> None:
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        referer = (request.headers.get("referer") or "").strip()
        if referer:
            try:
                from urllib.parse import urlparse

                parsed = urlparse(referer)
                origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
            except ValueError:
                origin = ""
    if origin and origin not in auth_allowed_origins():
        raise HTTPException(status_code=403, detail="Auth origin is not allowed")


def _is_production() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("NODE_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in {"prod", "production"} or bool(os.getenv("RENDER"))


def cookie_secure() -> bool:
    return _is_production() or frontend_url().startswith("https://")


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


def create_buyer_session_token(buyer: Buyer) -> str:
    now = int(time.time())
    return _signed_json_token(
        {
            "id": buyer.id,
            "email": normalize_buyer_email(buyer.email or ""),
            "legalName": buyer.legal_name or "OTDZEN Buyer",
            "homeState": buyer.home_state,
            "sessionVersion": int(buyer.session_version or 1),
            "iat": now,
            "exp": now + BUYER_SESSION_MAX_AGE_SECONDS,
        }
    )


def buyer_session_payload_from_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    payload = _read_signed_json_token(token)
    if not payload:
        return None
    try:
        buyer_id = int(payload.get("id"))
        expires_at = int(payload.get("exp"))
        session_version = int(payload.get("sessionVersion"))
    except (TypeError, ValueError):
        return None
    if buyer_id <= 0 or session_version <= 0 or expires_at <= int(time.time()):
        return None
    return payload


async def buyer_from_session_cookie(request: Request, db: AsyncSession) -> Buyer | None:
    payload = buyer_session_payload_from_token(request.cookies.get(BUYER_SESSION_COOKIE))
    if payload is None:
        return None
    buyer = await db.get(Buyer, int(payload["id"]))
    if (
        buyer is None
        or not buyer.active
        or int(buyer.session_version or 1) != int(payload["sessionVersion"])
    ):
        return None
    return buyer


def set_buyer_session_cookie(response: Response, buyer: Buyer) -> None:
    response.set_cookie(
        key=BUYER_SESSION_COOKIE,
        value=create_buyer_session_token(buyer),
        max_age=BUYER_SESSION_MAX_AGE_SECONDS,
        path="/",
        domain=session_cookie_domain(),
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


def clear_buyer_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=BUYER_SESSION_COOKIE,
        path="/",
        domain=session_cookie_domain(),
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


def _new_code_verifier() -> str:
    return _b64url_encode(secrets.token_bytes(48))


def _code_challenge(verifier: str) -> str:
    return _b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())


def create_google_oauth_state() -> tuple[GoogleOAuthState, str]:
    state = GoogleOAuthState(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=_new_code_verifier(),
    )
    cookie_value = _signed_json_token(
        {
            "state": state.state,
            "nonce": state.nonce,
            "code_verifier": state.code_verifier,
            "iat": int(time.time()),
            "exp": int(time.time()) + GOOGLE_OAUTH_STATE_MAX_AGE_SECONDS,
        }
    )
    return state, cookie_value


def read_google_oauth_state(token: str | None) -> GoogleOAuthState | None:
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
    code_verifier = str(payload.get("code_verifier") or "")
    if not state or not nonce or not code_verifier:
        return None
    return GoogleOAuthState(state=state, nonce=nonce, code_verifier=code_verifier)


def set_google_oauth_state_cookie(response: Response, cookie_value: str) -> None:
    response.set_cookie(
        key=GOOGLE_OAUTH_COOKIE,
        value=cookie_value,
        max_age=GOOGLE_OAUTH_STATE_MAX_AGE_SECONDS,
        path="/api/auth/google",
        domain=session_cookie_domain(),
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


def clear_google_oauth_state_cookie(response: Response) -> None:
    response.delete_cookie(
        key=GOOGLE_OAUTH_COOKIE,
        path="/api/auth/google",
        domain=session_cookie_domain(),
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


async def google_discovery() -> dict[str, Any]:
    issuer = google_issuer()
    now = time.time()
    cached = _DISCOVERY_CACHE.get(issuer)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]
    discovery_url = os.getenv("GOOGLE_OIDC_DISCOVERY_URL", "").strip() or f"{issuer}/.well-known/openid-configuration"
    payload = await _to_thread_fetch_json(discovery_url)
    discovered_issuer = str(payload.get("issuer") or "").rstrip("/")
    if discovered_issuer and discovered_issuer != issuer:
        raise OIDCConfigurationError("Google discovery issuer does not match configured issuer")
    _DISCOVERY_CACHE[issuer] = (now, payload)
    return payload


async def _to_thread_fetch_json(url: str) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(_fetch_json, url)


async def google_authorization_endpoint() -> str:
    configured = os.getenv("GOOGLE_OIDC_AUTHORIZATION_ENDPOINT", "").strip()
    if configured:
        return configured
    discovery = await google_discovery()
    endpoint = str(discovery.get("authorization_endpoint") or "").strip()
    if not endpoint:
        raise OIDCConfigurationError("Google authorization endpoint is not configured")
    return endpoint


async def google_token_endpoint() -> str:
    configured = os.getenv("GOOGLE_OIDC_TOKEN_ENDPOINT", "").strip()
    if configured:
        return configured
    discovery = await google_discovery()
    endpoint = str(discovery.get("token_endpoint") or "").strip()
    if not endpoint:
        raise OIDCConfigurationError("Google token endpoint is not configured")
    return endpoint


async def google_jwks() -> dict[str, Any]:
    static_jwks = os.getenv("GOOGLE_OIDC_JWKS_JSON", "").strip()
    if static_jwks:
        try:
            payload = json.loads(static_jwks)
        except ValueError as exc:
            raise OIDCConfigurationError("GOOGLE_OIDC_JWKS_JSON is malformed") from exc
        if not isinstance(payload, dict):
            raise OIDCConfigurationError("GOOGLE_OIDC_JWKS_JSON must be a JSON object")
        return payload

    discovery = await google_discovery()
    jwks_url = os.getenv("GOOGLE_OIDC_JWKS_URL", "").strip() or str(discovery.get("jwks_uri") or "").strip()
    if not jwks_url:
        raise OIDCConfigurationError("Google JWKS endpoint is not configured")
    now = time.time()
    cached = _JWKS_CACHE.get(jwks_url)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]
    payload = await _to_thread_fetch_json(jwks_url)
    _JWKS_CACHE[jwks_url] = (now, payload)
    return payload


async def build_google_authorization_url(request: Request, state: GoogleOAuthState) -> str:
    client_id = google_client_id()
    if not client_id:
        raise OIDCConfigurationError("GOOGLE_OAUTH_CLIENT_ID is required")
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": google_redirect_uri(request),
        "scope": GOOGLE_SCOPE,
        "state": state.state,
        "nonce": state.nonce,
        "code_challenge": _code_challenge(state.code_verifier),
        "code_challenge_method": "S256",
    }
    return f"{await google_authorization_endpoint()}?{urlencode(params)}"


async def exchange_google_authorization_code(request: Request, *, code: str, code_verifier: str) -> dict[str, Any]:
    client_id = google_client_id()
    client_secret = google_client_secret()
    if not client_id:
        raise OIDCConfigurationError("GOOGLE_OAUTH_CLIENT_ID is required")
    if not client_secret:
        raise OIDCConfigurationError("GOOGLE_OAUTH_CLIENT_SECRET is required")
    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "redirect_uri": google_redirect_uri(request),
        "code_verifier": code_verifier,
    }
    import asyncio

    return await asyncio.to_thread(_post_form_json, await google_token_endpoint(), form)


def _audience_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _validate_google_claims(claims: dict[str, Any], *, nonce: str) -> None:
    issuer = str(claims.get("iss") or "").rstrip("/")
    if issuer != google_issuer():
        raise OIDCAuthenticationError("Google ID token issuer is invalid")
    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise OIDCAuthenticationError("Google ID token subject is missing")
    if google_client_id() not in _audience_values(claims.get("aud")):
        raise OIDCAuthenticationError("Google ID token audience is invalid")
    try:
        expires_at = int(claims["exp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OIDCAuthenticationError("Google ID token expiration is missing") from exc
    if expires_at <= int(time.time()):
        raise OIDCAuthenticationError("Google ID token is expired")
    if str(claims.get("nonce") or "") != nonce:
        raise OIDCAuthenticationError("Google ID token nonce is invalid")


async def validate_google_id_token(token: str, *, nonce: str) -> dict[str, Any]:
    header, claims, signing_input, signature = _decode_jwt(token)
    alg = str(header.get("alg") or "").upper()
    if alg not in _ALLOWED_ALGORITHMS:
        raise OIDCAuthenticationError("Google ID token signing algorithm is not allowed")
    jwk = _select_jwk(await google_jwks(), header, alg)
    _verify_signature(jwk=jwk, alg=alg, signing_input=signing_input, signature=signature)
    _validate_id_token_type(header, claims)
    _validate_google_claims(claims, nonce=nonce)
    return claims


def _claim_email(claims: dict[str, Any]) -> str:
    return normalize_buyer_email(str(claims.get("email") or ""))


def _claim_email_verified(claims: dict[str, Any]) -> bool:
    value = claims.get("email_verified")
    return value is True or str(value).strip().lower() == "true"


def _claim_name(claims: dict[str, Any]) -> str:
    for key in ("name", "given_name", "email"):
        value = str(claims.get(key) or "").strip()
        if value:
            return value[:255]
    return "OTDZEN Buyer"


def _claim_picture(claims: dict[str, Any]) -> str | None:
    picture = str(claims.get("picture") or "").strip()
    if picture.startswith("https://"):
        return picture[:1024]
    return None


async def upsert_google_identity(db: AsyncSession, claims: dict[str, Any]) -> GoogleLoginResult:
    issuer = str(claims.get("iss") or "").rstrip("/")
    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise OIDCAuthenticationError("Google ID token subject is missing")

    result = await db.execute(
        select(AuthIdentity).where(AuthIdentity.provider == GOOGLE_PROVIDER, AuthIdentity.subject == subject)
    )
    identity = result.scalar_one_or_none()
    if identity is None:
        legacy_result = await db.execute(
            select(AuthIdentity).where(AuthIdentity.issuer == issuer, AuthIdentity.subject == subject)
        )
        identity = legacy_result.scalar_one_or_none()
        if identity is not None:
            identity.provider = GOOGLE_PROVIDER

    created_buyer = False
    email = _claim_email(claims)
    email_verified = _claim_email_verified(claims)
    name = _claim_name(claims)
    picture = _claim_picture(claims)
    now = utc_now()

    if identity is not None:
        identity.provider_subject = identity.provider_subject or subject
        buyer = await db.get(Buyer, identity.buyer_id)
        if buyer is None or not buyer.active:
            raise OIDCAuthenticationError("Google identity is not linked to an active buyer")
        previous_identity_email = normalize_buyer_email(identity.email or "")
        previous_identity_name = (identity.name or "").strip()
        created_identity = False
        linked_existing_buyer = False
    else:
        previous_identity_email = ""
        previous_identity_name = ""
        created_identity = True
        buyer = None
        if email:
            existing_email_result = await db.execute(select(Buyer).where(Buyer.email == email))
            existing_email_buyer = existing_email_result.scalar_one_or_none()
            if existing_email_buyer is not None and not existing_email_buyer.active:
                raise OIDCAuthenticationError("Google email is linked to an inactive buyer")
            if email_verified:
                buyer = existing_email_buyer
            elif existing_email_buyer is not None:
                raise OIDCAuthenticationError("Google email must be verified before linking an existing buyer")
        linked_existing_buyer = buyer is not None
        if buyer is None:
            if not email:
                raise OIDCAuthenticationError("Google ID token email is missing")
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
            provider=GOOGLE_PROVIDER,
            issuer=issuer,
            subject=subject,
            provider_subject=subject,
        )
        db.add(identity)

    identity.email = email or identity.email
    identity.email_verified = email_verified
    identity.name = name
    identity.picture_url = picture
    identity.updated_at = now
    identity.last_login_at = now

    if email and email_verified:
        current_buyer_email = normalize_buyer_email(buyer.email or "")
        email_belongs_to_google_identity = previous_identity_email and current_buyer_email == previous_identity_email
        email_unchanged = current_buyer_email == email
        if not current_buyer_email or email_unchanged or email_belongs_to_google_identity:
            other_buyer_result = await db.execute(
                select(Buyer).where(Buyer.email == email, Buyer.id != buyer.id)
            )
            if other_buyer_result.scalar_one_or_none() is None:
                buyer.email = email

    current_buyer_name = (buyer.legal_name or "").strip()
    if name and (not current_buyer_name or (previous_identity_name and current_buyer_name == previous_identity_name)):
        buyer.legal_name = name
    buyer.last_login_at = now

    await db.flush()
    return GoogleLoginResult(
        buyer=buyer,
        identity=identity,
        claims=claims,
        created_buyer=created_buyer,
        created_identity=created_identity,
        linked_existing_buyer=linked_existing_buyer,
    )


async def authenticate_google_callback(
    db: AsyncSession,
    request: Request,
    *,
    code: str,
    state: GoogleOAuthState,
) -> GoogleLoginResult:
    token_response = await exchange_google_authorization_code(
        request,
        code=code,
        code_verifier=state.code_verifier,
    )
    token_type = _normalized_token_type(token_response.get("token_type"))
    if token_type and token_type != "bearer":
        raise OIDCAuthenticationError("Google token response token_type must be Bearer")
    id_token = str(token_response.get("id_token") or "").strip()
    if not id_token:
        raise OIDCAuthenticationError("Google token response did not include an id_token")
    claims = await validate_google_id_token(id_token, nonce=state.nonce)
    return await upsert_google_identity(db, claims)


def frontend_redirect_path(created_buyer: bool) -> str:
    return "/intake" if created_buyer else "/dashboard"
