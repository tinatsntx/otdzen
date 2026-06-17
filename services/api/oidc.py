from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives import hashes
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import AuthIdentity, Buyer
from services.api.buyer_accounts import normalize_buyer_email
from services.billing.membership import default_buyer_membership_tier, normalize_membership_tier


class OIDCConfigurationError(RuntimeError):
    pass


class OIDCAuthenticationError(RuntimeError):
    pass


@dataclass(frozen=True)
class OIDCToken:
    header: dict[str, Any]
    claims: dict[str, Any]
    raw: str


@dataclass(frozen=True)
class OIDCBuyerAuthentication:
    buyer: Buyer
    identity: AuthIdentity
    id_token_claims: dict[str, Any]
    access_token_claims: dict[str, Any] | None = None


_DISCOVERY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 60 * 60
_DEFAULT_SCOPE = "openid profile email"
_DEFAULT_ALLOWED_ALGORITHMS = {"RS256", "RS384", "RS512"}


def reset_oidc_caches() -> None:
    _DISCOVERY_CACHE.clear()
    _JWKS_CACHE.clear()


def oidc_enabled() -> bool:
    return bool(_oidc_issuer() and _oidc_audience())


def _oidc_issuer() -> str:
    return os.getenv("OTDZEN_OIDC_ISSUER", "").strip().rstrip("/")


def _oidc_client_id() -> str:
    return os.getenv("OTDZEN_OIDC_CLIENT_ID", "").strip()


def _oidc_client_secret() -> str:
    return os.getenv("OTDZEN_OIDC_CLIENT_SECRET", "").strip()


def _oidc_audience() -> str:
    return os.getenv("OTDZEN_OIDC_AUDIENCE", "").strip() or _oidc_client_id()


def _oidc_timeout_seconds() -> float:
    raw = os.getenv("OTDZEN_OIDC_HTTP_TIMEOUT_SECONDS", "5").strip()
    try:
        return max(float(raw), 1)
    except ValueError:
        return 5


def _oidc_leeway_seconds() -> int:
    raw = os.getenv("OTDZEN_OIDC_CLOCK_SKEW_SECONDS", "60").strip()
    try:
        return max(int(raw), 0)
    except ValueError:
        return 60


def _allowed_algorithms() -> set[str]:
    raw = os.getenv("OTDZEN_OIDC_ALLOWED_ALGORITHMS", "").strip()
    if not raw:
        return set(_DEFAULT_ALLOWED_ALGORITHMS)
    return {item.strip().upper() for item in raw.split(",") if item.strip()}


def _allow_buyer_provisioning() -> bool:
    return os.getenv("OTDZEN_OIDC_ALLOW_BUYER_PROVISIONING", "").strip().lower() in {"1", "true", "yes", "on"}


def _allow_unverified_email_link() -> bool:
    return os.getenv("OTDZEN_OIDC_ALLOW_UNVERIFIED_EMAIL_LINK", "").strip().lower() in {"1", "true", "yes", "on"}


def _base64url_decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _decode_json_segment(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(_base64url_decode(value).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise OIDCAuthenticationError("OIDC token contains malformed JSON") from exc
    if not isinstance(parsed, dict):
        raise OIDCAuthenticationError("OIDC token segment must be a JSON object")
    return parsed


def _decode_jwt(token: str) -> tuple[dict[str, Any], dict[str, Any], bytes, bytes]:
    parts = token.split(".")
    if len(parts) != 3:
        raise OIDCAuthenticationError("OIDC token must be a compact JWT")

    header = _decode_json_segment(parts[0])
    claims = _decode_json_segment(parts[1])
    signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
    try:
        signature = _base64url_decode(parts[2])
    except ValueError as exc:
        raise OIDCAuthenticationError("OIDC token signature is malformed") from exc
    return header, claims, signing_input, signature


def _hash_for_alg(alg: str) -> hashes.HashAlgorithm:
    if alg == "RS256":
        return hashes.SHA256()
    if alg == "RS384":
        return hashes.SHA384()
    if alg == "RS512":
        return hashes.SHA512()
    raise OIDCAuthenticationError("OIDC token signing algorithm is not allowed")


def _jwk_to_rsa_public_key(jwk: dict[str, Any]) -> rsa.RSAPublicKey:
    if jwk.get("kty") != "RSA":
        raise OIDCAuthenticationError("OIDC signing key must be RSA")
    try:
        modulus = int.from_bytes(_base64url_decode(str(jwk["n"])), "big")
        exponent = int.from_bytes(_base64url_decode(str(jwk["e"])), "big")
    except (KeyError, ValueError) as exc:
        raise OIDCAuthenticationError("OIDC signing key is malformed") from exc
    return rsa.RSAPublicNumbers(exponent, modulus).public_key()


def _verify_signature(
    *,
    jwk: dict[str, Any],
    alg: str,
    signing_input: bytes,
    signature: bytes,
) -> None:
    public_key = _jwk_to_rsa_public_key(jwk)
    try:
        public_key.verify(signature, signing_input, padding.PKCS1v15(), _hash_for_alg(alg))
    except InvalidSignature as exc:
        raise OIDCAuthenticationError("OIDC token signature is invalid") from exc


def _fetch_json(url: str) -> dict[str, Any]:
    request = UrlRequest(url, headers={"accept": "application/json", "user-agent": "otdzen-api/oidc"})
    with urlopen(request, timeout=_oidc_timeout_seconds()) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise OIDCConfigurationError("OIDC endpoint did not return a JSON object")
    return payload


def _post_form_json(url: str, form: dict[str, str]) -> dict[str, Any]:
    encoded = urlencode(form).encode("utf-8")
    request = UrlRequest(
        url,
        data=encoded,
        headers={
            "accept": "application/json",
            "content-type": "application/x-www-form-urlencoded",
            "user-agent": "otdzen-api/oidc",
        },
        method="POST",
    )
    with urlopen(request, timeout=_oidc_timeout_seconds()) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise OIDCAuthenticationError("OIDC token endpoint did not return a JSON object")
    return payload


async def _discover_oidc_configuration() -> dict[str, Any]:
    issuer = _oidc_issuer()
    if not issuer:
        raise OIDCConfigurationError("OTDZEN_OIDC_ISSUER is required")

    now = time.time()
    cached = _DISCOVERY_CACHE.get(issuer)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]

    discovery_url = os.getenv("OTDZEN_OIDC_DISCOVERY_URL", "").strip() or f"{issuer}/.well-known/openid-configuration"
    payload = await asyncio.to_thread(_fetch_json, discovery_url)
    discovered_issuer = str(payload.get("issuer") or "").rstrip("/")
    if discovered_issuer and discovered_issuer != issuer:
        raise OIDCConfigurationError("OIDC discovery issuer does not match configured issuer")
    _DISCOVERY_CACHE[issuer] = (now, payload)
    return payload


async def oidc_authorization_endpoint() -> str:
    configured = os.getenv("OTDZEN_OIDC_AUTHORIZATION_ENDPOINT", "").strip()
    if configured:
        return configured
    discovery = await _discover_oidc_configuration()
    endpoint = str(discovery.get("authorization_endpoint") or "").strip()
    if not endpoint:
        raise OIDCConfigurationError("OIDC authorization endpoint is not configured")
    return endpoint


async def oidc_token_endpoint() -> str:
    configured = os.getenv("OTDZEN_OIDC_TOKEN_ENDPOINT", "").strip()
    if configured:
        return configured
    discovery = await _discover_oidc_configuration()
    endpoint = str(discovery.get("token_endpoint") or "").strip()
    if not endpoint:
        raise OIDCConfigurationError("OIDC token endpoint is not configured")
    return endpoint


async def oidc_jwks_url() -> str:
    configured = os.getenv("OTDZEN_OIDC_JWKS_URL", "").strip()
    if configured:
        return configured
    discovery = await _discover_oidc_configuration()
    endpoint = str(discovery.get("jwks_uri") or "").strip()
    if not endpoint:
        raise OIDCConfigurationError("OIDC JWKS endpoint is not configured")
    return endpoint


async def oidc_jwks() -> dict[str, Any]:
    static_jwks = os.getenv("OTDZEN_OIDC_JWKS_JSON", "").strip()
    if static_jwks:
        try:
            payload = json.loads(static_jwks)
        except ValueError as exc:
            raise OIDCConfigurationError("OTDZEN_OIDC_JWKS_JSON is malformed") from exc
        if not isinstance(payload, dict):
            raise OIDCConfigurationError("OTDZEN_OIDC_JWKS_JSON must be a JSON object")
        return payload

    url = await oidc_jwks_url()
    now = time.time()
    cached = _JWKS_CACHE.get(url)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]

    payload = await asyncio.to_thread(_fetch_json, url)
    _JWKS_CACHE[url] = (now, payload)
    return payload


def _select_jwk(jwks: dict[str, Any], header: dict[str, Any], alg: str) -> dict[str, Any]:
    keys = jwks.get("keys")
    if not isinstance(keys, list):
        raise OIDCConfigurationError("OIDC JWKS must contain a keys array")

    kid = str(header.get("kid") or "")
    candidates: list[dict[str, Any]] = []
    for raw_key in keys:
        if not isinstance(raw_key, dict):
            continue
        if raw_key.get("kty") != "RSA":
            continue
        if raw_key.get("use") not in {None, "sig"}:
            continue
        key_alg = str(raw_key.get("alg") or alg).upper()
        if key_alg != alg:
            continue
        if kid and str(raw_key.get("kid") or "") != kid:
            continue
        candidates.append(raw_key)

    if not candidates:
        raise OIDCAuthenticationError("No matching OIDC signing key was found")
    if not kid and len(candidates) > 1:
        raise OIDCAuthenticationError("OIDC token missing kid with multiple candidate signing keys")
    return candidates[0]


def _audience_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _validate_registered_claims(claims: dict[str, Any]) -> None:
    issuer = str(claims.get("iss") or "").rstrip("/")
    if issuer != _oidc_issuer():
        raise OIDCAuthenticationError("OIDC token issuer is invalid")

    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise OIDCAuthenticationError("OIDC token subject is missing")

    audience = _audience_values(claims.get("aud"))
    expected_audience = _oidc_audience()
    if not expected_audience or expected_audience not in audience:
        raise OIDCAuthenticationError("OIDC token audience is invalid")

    now = int(time.time())
    leeway = _oidc_leeway_seconds()
    try:
        expires_at = int(claims["exp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OIDCAuthenticationError("OIDC token expiration is missing") from exc
    if expires_at <= now - leeway:
        raise OIDCAuthenticationError("OIDC token is expired")

    not_before = claims.get("nbf")
    if not_before is not None:
        try:
            if int(not_before) > now + leeway:
                raise OIDCAuthenticationError("OIDC token is not active yet")
        except (TypeError, ValueError) as exc:
            raise OIDCAuthenticationError("OIDC token not-before claim is invalid") from exc


def _normalized_token_type(value: Any) -> str:
    return str(value or "").strip().lower()


def _validate_access_token_type(header: dict[str, Any], claims: dict[str, Any]) -> None:
    token_use = _normalized_token_type(claims.get("token_use"))
    if token_use:
        if token_use != "access":
            raise OIDCAuthenticationError("OIDC bearer token must be an access token")
        return

    claim_type = _normalized_token_type(claims.get("typ") or claims.get("token_type"))
    if claim_type:
        if claim_type in {"bearer", "access", "access_token", "at+jwt", "application/at+jwt"}:
            return
        raise OIDCAuthenticationError("OIDC bearer token type is invalid")

    header_type = _normalized_token_type(header.get("typ"))
    if header_type in {"at+jwt", "application/at+jwt"}:
        return
    if header_type in {"id_token", "id+jwt", "application/id+jwt"}:
        raise OIDCAuthenticationError("OIDC bearer token must not be an ID token")
    if ("scope" in claims or "scp" in claims) and "nonce" not in claims:
        return
    raise OIDCAuthenticationError("OIDC bearer token type is missing")


def _validate_id_token_type(header: dict[str, Any], claims: dict[str, Any]) -> None:
    token_use = _normalized_token_type(claims.get("token_use"))
    if token_use and token_use != "id":
        raise OIDCAuthenticationError("OIDC ID token type is invalid")

    claim_type = _normalized_token_type(claims.get("typ") or claims.get("token_type"))
    if claim_type in {"access", "access_token", "at+jwt", "application/at+jwt"}:
        raise OIDCAuthenticationError("OIDC ID token must not be an access token")

    header_type = _normalized_token_type(header.get("typ"))
    if header_type in {"at+jwt", "application/at+jwt"}:
        raise OIDCAuthenticationError("OIDC ID token must not be an access token")


async def _validate_jwt(token: str) -> OIDCToken:
    if not oidc_enabled():
        raise OIDCConfigurationError("OIDC is not configured")

    header, claims, signing_input, signature = _decode_jwt(token)
    alg = str(header.get("alg") or "").upper()
    if alg not in _allowed_algorithms():
        raise OIDCAuthenticationError("OIDC token signing algorithm is not allowed")

    jwks = await oidc_jwks()
    jwk = _select_jwk(jwks, header, alg)
    _verify_signature(jwk=jwk, alg=alg, signing_input=signing_input, signature=signature)
    _validate_registered_claims(claims)
    return OIDCToken(header=header, claims=claims, raw=token)


async def validate_oidc_access_token(token: str) -> OIDCToken:
    validated = await _validate_jwt(token)
    _validate_access_token_type(validated.header, validated.claims)
    return validated


async def validate_oidc_id_token(token: str, *, nonce: str | None = None) -> OIDCToken:
    validated = await _validate_jwt(token)
    _validate_id_token_type(validated.header, validated.claims)
    if nonce is not None and str(validated.claims.get("nonce") or "") != nonce:
        raise OIDCAuthenticationError("OIDC nonce is invalid")
    return validated


async def build_authorization_url(
    *,
    redirect_uri: str,
    code_challenge: str,
    state: str,
    nonce: str | None = None,
    scope: str | None = None,
) -> str:
    client_id = _oidc_client_id()
    if not client_id:
        raise OIDCConfigurationError("OTDZEN_OIDC_CLIENT_ID is required")
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope or _DEFAULT_SCOPE,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if nonce:
        params["nonce"] = nonce
    return f"{await oidc_authorization_endpoint()}?{urlencode(params)}"


async def exchange_authorization_code(
    *,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict[str, Any]:
    client_id = _oidc_client_id()
    if not client_id:
        raise OIDCConfigurationError("OTDZEN_OIDC_CLIENT_ID is required")

    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    client_secret = _oidc_client_secret()
    if client_secret:
        form["client_secret"] = client_secret
    return await asyncio.to_thread(_post_form_json, await oidc_token_endpoint(), form)


def _claim_email(claims: dict[str, Any]) -> str:
    return normalize_buyer_email(str(claims.get("email") or ""))


def _claim_email_verified(claims: dict[str, Any]) -> bool:
    return claims.get("email_verified") is True


def _claim_display_name(claims: dict[str, Any]) -> str:
    for key in ("name", "given_name", "preferred_username", "email"):
        value = str(claims.get(key) or "").strip()
        if value:
            return value[:255]
    return "OTDZEN Buyer"


def _claim_home_state(claims: dict[str, Any]) -> str | None:
    raw = str(claims.get("home_state") or claims.get("state") or "").strip().upper()
    if len(raw) == 2 and raw.isalpha():
        return raw
    return None


async def buyer_for_oidc_claims(
    db: AsyncSession,
    claims: dict[str, Any],
    *,
    create_if_missing: bool | None = None,
    link_existing_by_email: bool = True,
) -> tuple[Buyer, AuthIdentity] | None:
    issuer = str(claims.get("iss") or "").strip().rstrip("/")
    subject = str(claims.get("sub") or "").strip()
    if not issuer or not subject:
        return None

    result = await db.execute(
        select(AuthIdentity).where(AuthIdentity.issuer == issuer, AuthIdentity.subject == subject)
    )
    identity = result.scalar_one_or_none()
    if identity is not None:
        buyer = await db.get(Buyer, identity.buyer_id)
        if buyer is None or not buyer.active:
            return None
        now = utc_now()
        identity.provider_subject = identity.provider_subject or subject
        identity.last_login_at = now
        identity.updated_at = now
        identity.email = _claim_email(claims) or identity.email
        identity.email_verified = _claim_email_verified(claims)
        buyer.last_login_at = now
        await db.flush()
        return buyer, identity

    email = _claim_email(claims)
    email_verified = _claim_email_verified(claims)
    can_link_by_email = bool(link_existing_by_email and email and (email_verified or _allow_unverified_email_link()))
    if can_link_by_email:
        buyer_result = await db.execute(select(Buyer).where(Buyer.email == email))
        buyer = buyer_result.scalar_one_or_none()
        if buyer is not None and buyer.active:
            identity = AuthIdentity(
                buyer_id=buyer.id,
                provider="oidc",
                issuer=issuer,
                subject=subject,
                provider_subject=subject,
                email=email,
                email_verified=email_verified,
                last_login_at=utc_now(),
            )
            buyer.last_login_at = utc_now()
            db.add(identity)
            await db.flush()
            return buyer, identity

    should_create = _allow_buyer_provisioning() if create_if_missing is None else create_if_missing
    if not should_create or not can_link_by_email:
        return None

    buyer = Buyer(
        email=email,
        legal_name=_claim_display_name(claims),
        home_state=_claim_home_state(claims),
        password_hash=None,
        active=True,
        account_status="active",
        subscription_tier=normalize_membership_tier(None, default=default_buyer_membership_tier()),
    )
    db.add(buyer)
    await db.flush()

    identity = AuthIdentity(
        buyer_id=buyer.id,
        provider="oidc",
        issuer=issuer,
        subject=subject,
        provider_subject=subject,
        email=email,
        email_verified=email_verified,
        last_login_at=utc_now(),
    )
    buyer.last_login_at = utc_now()
    db.add(identity)
    await db.flush()
    return buyer, identity


async def authenticate_oidc_authorization_code(
    db: AsyncSession,
    *,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    nonce: str | None = None,
) -> OIDCBuyerAuthentication:
    token_response = await exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
    )
    token_type = _normalized_token_type(token_response.get("token_type"))
    if token_type and token_type != "bearer":
        raise OIDCAuthenticationError("OIDC token response token_type must be Bearer")

    id_token = str(token_response.get("id_token") or "").strip()
    if not id_token:
        raise OIDCAuthenticationError("OIDC token response did not include an id_token")
    validated_id_token = await validate_oidc_id_token(id_token, nonce=nonce)

    access_claims: dict[str, Any] | None = None
    access_token = str(token_response.get("access_token") or "").strip()
    if access_token:
        validated_access_token = await validate_oidc_access_token(access_token)
        access_subject = str(validated_access_token.claims.get("sub") or "").strip()
        id_subject = str(validated_id_token.claims.get("sub") or "").strip()
        if access_subject and access_subject != id_subject:
            raise OIDCAuthenticationError("OIDC access token subject does not match id_token subject")
        access_claims = validated_access_token.claims

    mapped = await buyer_for_oidc_claims(db, validated_id_token.claims)
    if mapped is None:
        raise OIDCAuthenticationError("OIDC identity is not linked to an active buyer")

    buyer, identity = mapped
    return OIDCBuyerAuthentication(
        buyer=buyer,
        identity=identity,
        id_token_claims=validated_id_token.claims,
        access_token_claims=access_claims,
    )


def bearer_token_from_authorization_header(value: str | None) -> str | None:
    if not value:
        return None
    parts = value.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None
