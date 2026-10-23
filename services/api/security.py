import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from threading import Lock

from fastapi import Request
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Match

from services.api.oidc import (
    OIDCAuthenticationError,
    OIDCConfigurationError,
    bearer_token_from_authorization_header,
    validate_oidc_access_token,
)
from services.api.google_auth import BUYER_SESSION_COOKIE, auth_allowed_origins, buyer_from_session_cookie
from packages.db.database import AsyncSessionLocal
from packages.db.models import OperatorUser


PUBLIC_PATHS = {"/health"}
PUBLIC_UNKEYED_API_PATHS = {"/api/launch-interest"}
PUBLIC_API_PREFIXES = ("/api/public/",)
WEBHOOK_PATHS = {
    "/api/webhooks/inbound-email",
    "/api/webhooks/sendgrid/events",
    "/api/webhooks/sendgrid/inbound",
    "/api/webhooks/stripe",
    "/api/webhooks/stripe/identity",
    "/api/webhooks/stripe/autopilot-activation",
    "/api/webhooks/stripe/checkout",
    "/api/webhooks/sms",
    "/api/webhooks/sms/status",
    "/api/webhooks/twilio/sms/inbound",
    "/api/webhooks/twilio/sms/status",
}
AUTH_API_PATHS = {
    "/api/auth/mobile/start",
    "/api/auth/mobile/exchange",
    "/api/auth/google/start",
    "/api/auth/google/callback",
    "/api/auth/apple/start",
    "/api/auth/apple/callback",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/register",
    "/api/auth/reset-password",
    "/api/auth/reset-password/confirm",
    "/api/auth/oidc/authorize-url",
    "/api/auth/oidc/callback",
    "/api/operator-auth/login",
}
CATALOG_API_PREFIX = "/api/vehicle-catalog/"
OPERATOR_EMAIL_HEADER = "x-otdzen-operator-email"
OPERATOR_ROLE_HEADER = "x-otdzen-operator-role"
OPERATOR_SESSION_VERSION_HEADER = "x-otdzen-operator-session-version"
OPERATOR_TOKEN_HEADER = "x-otdzen-operator-token"

DEFAULT_ALLOWED_ORIGINS = [
    "https://otdzen.app",
    "https://www.otdzen.app",
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
]

DEFAULT_ALLOWED_HOSTS = [
    "api.otdzen.app",
    "otdzen-api.onrender.com",
    "localhost",
    "127.0.0.1",
]

MAX_RATE_LIMIT_BUCKETS = 10_000
_rate_limit_store: OrderedDict[str, deque[float]] = OrderedDict()
_rate_limit_lock = Lock()
_LOCAL_HOSTS = {"localhost"}
_TEST_CLIENT_HOSTS = {"testclient", "testserver"}
_DEFAULT_TRUSTED_PROXY_CIDRS = [
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "fc00::/7",
    "fe80::/10",
]

IPAddress = IPv4Address | IPv6Address
IPNetwork = IPv4Network | IPv6Network


def _csv_env(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


def get_allowed_origins() -> list[str]:
    auth_origins = os.getenv("AUTH_ALLOWED_ORIGINS", "").strip()
    if auth_origins:
        return sorted(auth_allowed_origins())
    return _csv_env("OTDZEN_ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS)


def get_allowed_hosts() -> list[str]:
    return _csv_env("OTDZEN_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)


def get_internal_api_key() -> str:
    return os.getenv("OTDZEN_API_INTERNAL_KEY", "").strip()


def _rate_limit_window_seconds() -> int:
    return int(os.getenv("OTDZEN_RATE_LIMIT_WINDOW_SECONDS", "60"))


def _read_rate_limit() -> int:
    return int(os.getenv("OTDZEN_READ_RATE_LIMIT", "120"))


def _write_rate_limit() -> int:
    return int(os.getenv("OTDZEN_WRITE_RATE_LIMIT", "30"))


def _auth_write_rate_limit() -> int:
    return int(os.getenv("OTDZEN_AUTH_WRITE_RATE_LIMIT", "8"))


def _catalog_read_rate_limit() -> int:
    return int(os.getenv("OTDZEN_CATALOG_READ_RATE_LIMIT", "90"))


def _truthy_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_ip(value: str | None) -> IPAddress | None:
    candidate = (value or "").strip().strip('"')
    if not candidate:
        return None
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    elif candidate.count(":") == 1:
        host_part, maybe_port = candidate.rsplit(":", 1)
        if maybe_port.isdigit():
            candidate = host_part
    try:
        return ip_address(candidate)
    except ValueError:
        return None


def _trusted_proxy_networks() -> list[IPNetwork]:
    raw_networks = [*_DEFAULT_TRUSTED_PROXY_CIDRS, *_csv_env("OTDZEN_TRUSTED_PROXY_IPS", [])]
    networks: list[IPNetwork] = []
    for raw in raw_networks:
        try:
            networks.append(ip_network(raw, strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted_proxy_ip(candidate: IPAddress) -> bool:
    return any(candidate in network for network in _trusted_proxy_networks())


def _is_trusted_proxy_host(host: str | None) -> bool:
    normalized = (host or "").strip().lower()
    if normalized in _TEST_CLIENT_HOSTS:
        return True
    parsed = _parse_ip(normalized)
    return bool(parsed and _is_trusted_proxy_ip(parsed))


def _forwarded_for_ips(header_value: str) -> list[IPAddress]:
    parsed: list[IPAddress] = []
    for raw_part in header_value.split(","):
        candidate = _parse_ip(raw_part)
        if candidate is not None:
            parsed.append(candidate)
    return parsed


def _client_ip(request: Request) -> str:
    peer_host = request.client.host if request.client and request.client.host else ""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded and _is_trusted_proxy_host(peer_host):
        forwarded_ips = _forwarded_for_ips(forwarded)
        for candidate in reversed(forwarded_ips):
            if not _is_trusted_proxy_ip(candidate):
                return str(candidate)
        if forwarded_ips:
            return str(forwarded_ips[-1])
    if peer_host:
        return peer_host
    return "unknown"


def _rate_limit_for_request(path: str, method: str) -> int:
    if path in AUTH_API_PATHS and method not in {"GET", "HEAD", "OPTIONS"}:
        return _auth_write_rate_limit()
    if path.startswith(CATALOG_API_PREFIX) and method in {"GET", "HEAD", "OPTIONS"}:
        return _catalog_read_rate_limit()
    return _read_rate_limit() if method in {"GET", "HEAD", "OPTIONS"} else _write_rate_limit()


def reset_rate_limit_store() -> None:
    with _rate_limit_lock:
        _rate_limit_store.clear()


def _authorize_request(request: Request) -> bool:
    internal_key = get_internal_api_key()
    supplied_key = request.headers.get("x-otdzen-internal-key", "")

    if internal_key and supplied_key and secrets.compare_digest(supplied_key, internal_key):
        return True

    if request.url.path in WEBHOOK_PATHS:
        return True

    if not internal_key:
        if not _truthy_env("OTDZEN_ALLOW_UNKEYED_LOCAL_API", True) or not _is_local_request(request):
            return False
        origin = request.headers.get("origin", "")
        return not origin or origin in get_allowed_origins()

    return False


async def _authorize_oidc_bearer_request(request: Request) -> bool:
    token = bearer_token_from_authorization_header(request.headers.get("authorization"))
    if not token:
        return False

    try:
        validated = await validate_oidc_access_token(token)
    except (OIDCAuthenticationError, OIDCConfigurationError) as exc:
        request.state.oidc_auth_error = str(exc)
        return False

    request.state.oidc_access_token_claims = validated.claims
    return True


async def _authorize_buyer_session_request(request: Request) -> bool:
    if not request.cookies.get(BUYER_SESSION_COOKIE):
        return False
    try:
        async with AsyncSessionLocal() as db:
            return await buyer_from_session_cookie(request, db) is not None
    except OIDCConfigurationError:
        return False


def _operator_session_secret() -> str:
    return os.getenv("OTDZEN_OPERATOR_SESSION_SECRET", "").strip()


def _is_production_environment() -> bool:
    environment = (
        os.getenv("OTDZEN_ENV", "").strip().lower()
        or os.getenv("ENVIRONMENT", "").strip().lower()
    )
    return environment in {"prod", "production"} or bool(os.getenv("RENDER"))


def _decode_operator_session_token(token: str) -> dict | None:
    """Verify a Next-minted ``payload.signature`` operator token.

    The payload is base64url JSON signed with HMAC-SHA256 using the shared
    ``OTDZEN_OPERATOR_SESSION_SECRET``. Returns claims only when the signature
    verifies and the token is unexpired.
    """
    payload_b64, separator, signature = token.partition(".")
    if not separator or not payload_b64 or not signature:
        return None

    secret = _operator_session_secret()
    if not secret:
        return None

    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    if not secrets.compare_digest(expected, signature):
        return None

    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(claims, dict):
        return None

    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or exp <= time.time():
        return None
    return claims


async def _authorize_operator_identity(request: Request) -> bool:
    email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    role = request.headers.get(OPERATOR_ROLE_HEADER, "").strip().lower()
    raw_version = request.headers.get(OPERATOR_SESSION_VERSION_HEADER, "").strip()
    raw_token = request.headers.get(OPERATOR_TOKEN_HEADER, "").strip()
    if not email and not role and not raw_version:
        return True
    if not email or role not in {"admin", "operator"}:
        return False

    # When the shared session secret is configured, operator identity requires
    # the signed token minted by the web tier — bare header assertions with
    # only the internal key are rejected.
    if _operator_session_secret():
        claims = _decode_operator_session_token(raw_token) if raw_token else None
        if claims is None:
            return False
        claim_email = str(claims.get("email") or "").strip().lower()
        claim_role = str(claims.get("role") or "").strip().lower()
        claim_name = str(claims.get("name") or "")
        claim_version = claims.get("sessionVersion")
        if (
            claim_email != email
            or claim_role != role
            or not isinstance(claim_version, int)
            or claim_version < 0
        ):
            return False
        if claim_version <= 0:
            request.state.operator_identity_authorized = True
            request.state.operator_name = claim_name
            return True
        session_version = claim_version
    else:
        # Internal service assertions predate browser session versions. They
        # remain inside the internal-key boundary when no session secret is
        # configured; every browser-issued session is versioned. In production
        # the shared secret is mandatory — header-only assertions are denied
        # rather than trusted.
        if _is_production_environment():
            return False
        if not raw_version:
            request.state.operator_identity_authorized = True
            return True

        try:
            session_version = int(raw_version)
        except ValueError:
            return False
        if session_version <= 0:
            return False

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(OperatorUser).where(OperatorUser.email == email).limit(1)
        )
        operator = result.scalar_one_or_none()
    if (
        operator is None
        or not operator.active
        or operator.role.strip().lower() != role
        or int(operator.session_version or 1) != session_version
    ):
        return False

    request.state.operator_identity_authorized = True
    return True


def _is_local_request(request: Request) -> bool:
    client_host = request.client.host if request.client else None
    if _is_loopback_host(client_host):
        return True
    if (client_host or "").strip().lower() in _TEST_CLIENT_HOSTS and _is_loopback_host(request.url.hostname):
        return True
    return False


def _is_loopback_host(host: str | None) -> bool:
    normalized = (host or "").strip().lower()
    if normalized in _LOCAL_HOSTS:
        return True
    parsed = _parse_ip(normalized)
    return bool(parsed and parsed.is_loopback)


class ApiAccessMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Response]) -> Response:
        path = request.url.path

        if path in PUBLIC_PATHS or path in PUBLIC_UNKEYED_API_PATHS or path.startswith(PUBLIC_API_PREFIXES):
            return await call_next(request)

        if request.method == "OPTIONS":
            return await call_next(request)

        if not path.startswith("/api/"):
            return await call_next(request)

        if path == "/api/auth/me":
            oidc_token_supplied = bool(bearer_token_from_authorization_header(request.headers.get("authorization")))
            if oidc_token_supplied and not await _authorize_oidc_bearer_request(request):
                return JSONResponse(
                    {"detail": "Invalid OIDC access token"},
                    status_code=401,
                    headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
                )
            if _authorize_request(request):
                request.state.api_access_authorized = True
                if not await _authorize_operator_identity(request):
                    return JSONResponse(
                        {"detail": "Invalid or revoked operator session"},
                        status_code=403,
                    )
            return await call_next(request)

        if path in AUTH_API_PATHS:
            return await call_next(request)

        api_key_authorized = _authorize_request(request)
        if api_key_authorized:
            request.state.api_access_authorized = True
            if not await _authorize_operator_identity(request):
                return JSONResponse(
                    {"detail": "Invalid or revoked operator session"},
                    status_code=403,
                )

        if not api_key_authorized:
            if await _authorize_buyer_session_request(request):
                return await call_next(request)

            oidc_token_supplied = bool(bearer_token_from_authorization_header(request.headers.get("authorization")))
            if oidc_token_supplied and not await _authorize_oidc_bearer_request(request):
                return JSONResponse(
                    {"detail": "Invalid OIDC access token"},
                    status_code=401,
                    headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
                )

            if oidc_token_supplied:
                return await call_next(request)

            return JSONResponse({"detail": "Forbidden"}, status_code=403)

        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Response]) -> Response:
        path = request.url.path

        if path in PUBLIC_PATHS:
            return await call_next(request)

        limit = _rate_limit_for_request(path, request.method)
        window_seconds = _rate_limit_window_seconds()
        # Middleware runs before routing. Match the registered path template so
        # IDs and unknown paths cannot mint fresh quotas or permanent keys.
        route_path = "<unmatched>"
        for route in request.app.routes:
            match, _ = route.matches(request.scope)
            if match != Match.NONE:
                route_path = route.path
                break
        method = request.method if request.method in {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE", "TRACE", "CONNECT"} else "OTHER"
        client_key = f"{_client_ip(request)}:{method}:{route_path}"
        now = time.time()

        with _rate_limit_lock:
            # Order tracks the last accepted timestamp. Expire idle buckets on
            # any request, without waiting for the same client/path to return.
            while _rate_limit_store:
                oldest_key = next(iter(_rate_limit_store))
                if now - _rate_limit_store[oldest_key][-1] <= window_seconds:
                    break
                del _rate_limit_store[oldest_key]
            entries = _rate_limit_store.get(client_key)
            if entries is None:
                if len(_rate_limit_store) >= MAX_RATE_LIMIT_BUCKETS:
                    return JSONResponse(
                        {"detail": "Too many requests"}, status_code=429,
                        headers={"Retry-After": str(window_seconds)},
                    )
                entries = deque()
                _rate_limit_store[client_key] = entries
            while entries and now - entries[0] > window_seconds:
                entries.popleft()

            if len(entries) >= limit:
                retry_after = max(int(window_seconds - (now - entries[0])), 1) if entries else window_seconds
                return JSONResponse(
                    {"detail": "Too many requests"},
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )

            entries.append(now)
            _rate_limit_store.move_to_end(client_key)
            remaining = max(limit - len(entries), 0)

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Window"] = str(window_seconds)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Response]) -> Response:
        response = await call_next(request)
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.scheme == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload")
        return response
