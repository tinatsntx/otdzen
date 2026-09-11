from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


REPORT_VERSION = "production-public-smoke-v1"
DEFAULT_API_BASE_URL = "https://api.otdzen.app"
DEFAULT_WEB_BASE_URL = "https://otdzen.app"
DEFAULT_TIMEOUT_SECONDS = 20.0
BUYER_SESSION_COOKIE_NAME = "otdzen_buyer_session"
ENTITLEMENT_PROBE_BOUNDARY = "otdzen-public-smoke-empty-upload"
REDACTED_VALUE = "[REDACTED]"


class PublicSmokeHttpResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status_code: int
    payload: Any = None
    text: str = ""


class PublicSmokeEndpointResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    method: str = "GET"
    url: str
    expected_status_code: int
    status_code: int | None = None
    passed: bool = False
    duration_ms: int | None = None
    reason: str | None = None
    required_texts: list[str] = Field(default_factory=list)
    missing_texts: list[str] = Field(default_factory=list)
    response_summary: dict[str, Any] = Field(default_factory=dict)


class ProductionPublicSmokeReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_version: str = REPORT_VERSION
    status: str
    passed: bool
    api_base_url: str
    web_base_url: str
    endpoint_count: int
    passed_count: int
    failed_count: int
    failures: list[str] = Field(default_factory=list)
    endpoints: list[PublicSmokeEndpointResult] = Field(default_factory=list)
    read_only: bool = True
    non_executing: bool = True
    external_provider_called: bool = False
    outbound_record_created: bool = False
    live_outbound_enabled: bool = False


@dataclass(frozen=True)
class ProductionPublicSmokeConfig:
    api_base_url: str = DEFAULT_API_BASE_URL
    web_base_url: str = DEFAULT_WEB_BASE_URL
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    buyer_session_cookie: str | None = field(default=None, repr=False)
    entitlement_request_id: int | None = None

    @property
    def normalized_api_base_url(self) -> str:
        return self.api_base_url.rstrip("/")

    @property
    def normalized_web_base_url(self) -> str:
        return self.web_base_url.rstrip("/")

    @property
    def entitlement_probe_configured(self) -> bool:
        return bool(self.buyer_session_cookie and self.entitlement_request_id)

    @property
    def redaction_secrets(self) -> tuple[str, ...]:
        if not self.buyer_session_cookie:
            return ()
        normalized = self.buyer_session_cookie.strip()
        cookie_prefix = f"{BUYER_SESSION_COOKIE_NAME}="
        if normalized.startswith(cookie_prefix):
            cookie_value = normalized[len(cookie_prefix) :].split(";", 1)[0]
            return tuple(
                value
                for value in (normalized, cookie_value)
                if value
            )
        return (normalized,)


Transport = Callable[
    [str, str, dict[str, str], bytes | None, float],
    PublicSmokeHttpResponse,
]


@dataclass(frozen=True)
class EndpointSpec:
    name: str
    url: str
    expected_status_code: int
    method: str = "GET"
    headers: tuple[tuple[str, str], ...] = ()
    body: bytes | None = None
    required_texts: tuple[str, ...] = ()
    expected_json_status: str | None = None
    expected_detail_code: str | None = None
    expected_json_fields: dict[str, Any] | None = None


def _env_first(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return None


def config_from_env() -> ProductionPublicSmokeConfig:
    raw_request_id = _env_first("OTDZEN_PUBLIC_SMOKE_ENTITLEMENT_REQUEST_ID")
    return ProductionPublicSmokeConfig(
        api_base_url=_env_first("OTDZEN_PUBLIC_SMOKE_API_URL") or DEFAULT_API_BASE_URL,
        web_base_url=_env_first("OTDZEN_PUBLIC_SMOKE_WEB_URL") or DEFAULT_WEB_BASE_URL,
        timeout_seconds=float(_env_first("OTDZEN_PUBLIC_SMOKE_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS),
        buyer_session_cookie=_env_first(
            "OTDZEN_PUBLIC_SMOKE_BUYER_SESSION_COOKIE"
        ),
        entitlement_request_id=int(raw_request_id) if raw_request_id else None,
    )


def _url_for(base_url: str, path: str) -> str:
    return f"{base_url}{path if path.startswith('/') else '/' + path}"


def _buyer_cookie_header(cookie: str) -> str:
    normalized = cookie.strip()
    if normalized.startswith(f"{BUYER_SESSION_COOKIE_NAME}="):
        return normalized
    return f"{BUYER_SESSION_COOKIE_NAME}={normalized}"


def _empty_upload_body() -> bytes:
    return (
        f"--{ENTITLEMENT_PROBE_BOUNDARY}\r\n"
        'Content-Disposition: form-data; name="file"; filename="empty.txt"\r\n'
        "Content-Type: text/plain\r\n"
        "\r\n"
        "\r\n"
        f"--{ENTITLEMENT_PROBE_BOUNDARY}--\r\n"
    ).encode("utf-8")


def _endpoint_specs(config: ProductionPublicSmokeConfig) -> list[EndpointSpec]:
    api_base = config.normalized_api_base_url
    web_base = config.normalized_web_base_url
    specs = [
        EndpointSpec(
            name="api_health",
            url=_url_for(api_base, "/health"),
            expected_status_code=200,
            expected_json_status="ok",
        ),
        EndpointSpec(
            name="public_home",
            url=_url_for(web_base, "/"),
            expected_status_code=200,
            required_texts=(
                "Upload my quote",
                "A dealer worksheet goes in. A clean OTD board comes out.",
                "Run sample teardown",
                "Apply for the $99 Texas pilot",
                "Start deal check",
            ),
        ),
        EndpointSpec(
            name="public_quote_audit",
            url=_url_for(web_base, "/audit"),
            expected_status_code=200,
            required_texts=(
                "Start with the quote you already have.",
                "Upload or paste a dealer quote.",
            ),
        ),
        EndpointSpec(
            name="public_sample_teardown",
            url=_url_for(web_base, "/sample-teardown"),
            expected_status_code=200,
            required_texts=(
                "Watch a messy dealer quote become a clean OTD board.",
                "2025 Toyota Camry XSE AWD",
                "Approval wall preview",
            ),
        ),
        EndpointSpec(
            name="public_dealer_fee_checker",
            url=_url_for(web_base, "/dealer-fee-checker"),
            expected_status_code=200,
            required_texts=(
                "Check dealer fees before they become your deal.",
                "Mandatory, optional, suspicious, or unclear.",
                "Upload my quote",
            ),
        ),
        EndpointSpec(
            name="public_otd_calculator",
            url=_url_for(web_base, "/out-the-door-price-calculator"),
            expected_status_code=200,
            required_texts=(
                "Estimate the real price before the dealership visit.",
                "Dealer-controlled fees subtotal",
                "This is an estimate, not tax, legal, or financing advice.",
            ),
        ),
        EndpointSpec(
            name="admin_registry_without_credentials",
            url=_url_for(api_base, "/api/admin/autopilot-execution-providers"),
            expected_status_code=403,
        ),
        EndpointSpec(
            name="checkout_without_credentials",
            url=_url_for(api_base, "/api/checkout-sessions"),
            method="POST",
            expected_status_code=403,
            headers=(("Content-Type", "application/json"),),
            body=json.dumps(
                {
                    "package_id": "deal_check_pass",
                    "idempotency_key": "production-public-smoke-denial",
                },
                separators=(",", ":"),
            ).encode("utf-8"),
        ),
    ]
    if config.buyer_session_cookie:
        specs.append(
            EndpointSpec(
                name="checkout_availability_for_buyer",
                url=_url_for(api_base, "/api/checkout-sessions/availability"),
                expected_status_code=200,
                headers=(
                    (
                        "Cookie",
                        _buyer_cookie_header(config.buyer_session_cookie or ""),
                    ),
                ),
                expected_json_fields={
                    "checkout_available": True,
                    "buyer_allowed": True,
                },
            )
        )
    if config.entitlement_probe_configured:
        specs.append(
            EndpointSpec(
                name="closing_audit_without_entitlement",
                url=_url_for(
                    api_base,
                    (
                        f"/api/vehicle-requests/{config.entitlement_request_id}"
                        "/closing-audits"
                    ),
                ),
                method="POST",
                expected_status_code=402,
                expected_detail_code="entitlement_required",
                headers=(
                    (
                        "Content-Type",
                        (
                            "multipart/form-data; boundary="
                            f"{ENTITLEMENT_PROBE_BOUNDARY}"
                        ),
                    ),
                    (
                        "Cookie",
                        _buyer_cookie_header(config.buyer_session_cookie or ""),
                    ),
                ),
                body=_empty_upload_body(),
            )
        )
    return specs


def _parse_json(raw: str) -> Any:
    if not raw.strip():
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _http_request(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout_seconds: float,
) -> PublicSmokeHttpResponse:
    request = urllib.request.Request(
        url=url,
        data=body,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return PublicSmokeHttpResponse(
                status_code=int(response.status),
                payload=_parse_json(raw),
                text=raw,
            )
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return PublicSmokeHttpResponse(
            status_code=int(exc.code),
            payload=_parse_json(raw),
            text=raw,
        )


def _redact_text(value: str, secrets: tuple[str, ...]) -> str:
    redacted = value
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, REDACTED_VALUE)
    return redacted


def _redact_value(value: Any, secrets: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        return _redact_text(value, secrets)
    if isinstance(value, dict):
        return {
            str(key): _redact_value(item, secrets)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item, secrets) for item in value]
    return value


def _response_summary(
    response: PublicSmokeHttpResponse,
    *,
    secrets: tuple[str, ...],
) -> dict[str, Any]:
    if isinstance(response.payload, dict):
        summary: dict[str, Any] = {"type": "object"}
        if "status" in response.payload:
            summary["status"] = _redact_value(
                response.payload.get("status"),
                secrets,
            )
        if "detail" in response.payload:
            summary["detail"] = _redact_value(
                response.payload.get("detail"),
                secrets,
            )
        return summary
    return {"type": "html" if response.text.lstrip().startswith("<") else type(response.payload).__name__}


def _evaluate_endpoint(
    spec: EndpointSpec,
    response: PublicSmokeHttpResponse,
    duration_ms: int,
    *,
    secrets: tuple[str, ...],
) -> PublicSmokeEndpointResult:
    missing_texts = [text for text in spec.required_texts if text not in response.text]
    reason = None
    if response.status_code != spec.expected_status_code:
        reason = f"Expected HTTP {spec.expected_status_code}, got HTTP {response.status_code}."
    elif missing_texts:
        reason = f"Missing expected public copy: {', '.join(missing_texts)}."
    elif spec.expected_json_status is not None:
        if not isinstance(response.payload, dict) or response.payload.get("status") != spec.expected_json_status:
            reason = f"Expected JSON status {spec.expected_json_status!r}."
    elif spec.expected_json_fields is not None:
        if not isinstance(response.payload, dict):
            reason = "Expected a JSON object payload."
        else:
            mismatched = {
                key: response.payload.get(key)
                for key, expected in spec.expected_json_fields.items()
                if response.payload.get(key) != expected
            }
            if mismatched:
                reason = f"Expected JSON fields {spec.expected_json_fields!r}; mismatched values: {mismatched!r}."
    elif spec.expected_detail_code is not None:
        detail = (
            response.payload.get("detail")
            if isinstance(response.payload, dict)
            else None
        )
        detail_code = detail.get("code") if isinstance(detail, dict) else None
        if detail_code != spec.expected_detail_code:
            reason = (
                f"Expected error detail code {spec.expected_detail_code!r}, "
                f"got {detail_code!r}."
            )
    return PublicSmokeEndpointResult(
        name=spec.name,
        method=spec.method,
        url=spec.url,
        expected_status_code=spec.expected_status_code,
        status_code=response.status_code,
        passed=reason is None,
        duration_ms=duration_ms,
        reason=_redact_text(reason, secrets) if reason else None,
        required_texts=list(spec.required_texts),
        missing_texts=missing_texts,
        response_summary=_response_summary(response, secrets=secrets),
    )


def run_production_public_smoke(
    config: ProductionPublicSmokeConfig,
    *,
    transport: Transport | None = None,
) -> ProductionPublicSmokeReport:
    http_request = transport or _http_request
    secrets = config.redaction_secrets
    endpoints: list[PublicSmokeEndpointResult] = []
    for spec in _endpoint_specs(config):
        started = time.perf_counter()
        try:
            response = http_request(
                spec.method,
                spec.url,
                dict(spec.headers),
                spec.body,
                config.timeout_seconds,
            )
            duration_ms = int((time.perf_counter() - started) * 1000)
            endpoints.append(
                _evaluate_endpoint(
                    spec,
                    response,
                    duration_ms,
                    secrets=secrets,
                )
            )
        except Exception as exc:  # pragma: no cover - exact network exceptions vary by runtime
            endpoints.append(
                PublicSmokeEndpointResult(
                    name=spec.name,
                    method=spec.method,
                    url=spec.url,
                    expected_status_code=spec.expected_status_code,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    reason=_redact_text(
                        f"Probe failed before receiving a response: {exc}",
                        secrets,
                    ),
                )
            )

    failures = [
        f"{endpoint.name}: {endpoint.reason or 'failed'}"
        for endpoint in endpoints
        if not endpoint.passed
    ]
    passed_count = sum(1 for endpoint in endpoints if endpoint.passed)
    failed_count = len(failures)
    return ProductionPublicSmokeReport(
        status="failed" if failed_count else "passed",
        passed=failed_count == 0,
        api_base_url=config.normalized_api_base_url,
        web_base_url=config.normalized_web_base_url,
        endpoint_count=len(endpoints),
        passed_count=passed_count,
        failed_count=failed_count,
        failures=failures,
        endpoints=endpoints,
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run read-only OTDZEN public production smoke probes.")
    parser.add_argument("--api-base-url", default=None, help="API base URL, default https://api.otdzen.app")
    parser.add_argument("--web-base-url", default=None, help="Web base URL, default https://otdzen.app")
    parser.add_argument("--timeout-seconds", type=float, default=None, help="HTTP timeout in seconds")
    parser.add_argument("--compact", action="store_true", help="Print compact JSON")
    return parser


def _config_from_args(args: argparse.Namespace) -> ProductionPublicSmokeConfig:
    env_config = config_from_env()
    return ProductionPublicSmokeConfig(
        api_base_url=args.api_base_url or env_config.api_base_url,
        web_base_url=args.web_base_url or env_config.web_base_url,
        timeout_seconds=args.timeout_seconds if args.timeout_seconds is not None else env_config.timeout_seconds,
        buyer_session_cookie=env_config.buyer_session_cookie,
        entitlement_request_id=env_config.entitlement_request_id,
    )


def main() -> int:
    args = _build_arg_parser().parse_args()
    report = run_production_public_smoke(_config_from_args(args))
    print(report.model_dump_json(indent=None if args.compact else 2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
