import os
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response


PUBLIC_PATHS = {"/health"}
PUBLIC_API_PREFIXES = ("/api/public/",)
WEBHOOK_PATHS = {
    "/api/webhooks/inbound-email",
    "/api/webhooks/sendgrid/events",
    "/api/webhooks/sendgrid/inbound",
    "/api/webhooks/twilio/sms/inbound",
    "/api/webhooks/twilio/sms/status",
}
AUTH_API_PATHS = {"/api/auth/login", "/api/auth/register"}
CATALOG_API_PREFIX = "/api/vehicle-catalog/"

DEFAULT_ALLOWED_ORIGINS = [
    "https://otdzen.com",
    "https://www.otdzen.com",
    "https://otdzen.app",
    "https://www.otdzen.app",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

DEFAULT_ALLOWED_HOSTS = [
    "api.otdzen.com",
    "api.otdzen.app",
    "otdzen-api.onrender.com",
    "localhost",
    "127.0.0.1",
]

_rate_limit_store: dict[str, deque[float]] = defaultdict(deque)
_rate_limit_lock = Lock()


def _csv_env(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


def get_allowed_origins() -> list[str]:
    return _csv_env("OTDZEN_ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS)


def get_allowed_hosts() -> list[str]:
    return _csv_env("OTDZEN_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)


def get_internal_api_key() -> str:
    return os.getenv("OTDZEN_API_INTERNAL_KEY", "").strip()


def get_inbound_webhook_secret() -> str:
    return os.getenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "").strip()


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


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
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

    # Local development fallback when no internal key is configured.
    if not internal_key:
        origin = request.headers.get("origin", "")
        return not origin or origin in get_allowed_origins()

    return False


class ApiAccessMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Response]) -> Response:
        path = request.url.path

        if path in PUBLIC_PATHS or path.startswith(PUBLIC_API_PREFIXES):
            return await call_next(request)

        if request.method == "OPTIONS":
            return await call_next(request)

        if not path.startswith("/api/"):
            return await call_next(request)

        if not _authorize_request(request):
            return JSONResponse({"detail": "Forbidden"}, status_code=403)

        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Response]) -> Response:
        path = request.url.path

        if path in PUBLIC_PATHS:
            return await call_next(request)

        limit = _rate_limit_for_request(path, request.method)
        window_seconds = _rate_limit_window_seconds()
        client_key = f"{_client_ip(request)}:{request.method}:{path}"
        now = time.time()

        with _rate_limit_lock:
            entries = _rate_limit_store[client_key]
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
