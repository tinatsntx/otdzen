from __future__ import annotations

import argparse
import json
import os
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


REPORT_VERSION = "operator-authenticated-smoke-v1"
DEFAULT_TIMEOUT_SECONDS = 20.0
FOUNDING_ACCESS_ENDPOINT_NAMES = {
    "launch_interest_summary",
    "launch_interest_queue",
    "launch_interest_evidence_snapshots",
    "launch_interest_release_candidate_bundles",
    "launch_interest_detail",
    "launch_interest_evidence_snapshot_detail",
    "launch_interest_release_candidate_bundle_detail",
}
FOUNDING_ACCESS_PRIVACY_FORBIDDEN_KEYS = {
    "approval_note",
    "email",
    "full_zip",
    "internal_note",
    "invite_approval_note",
    "normalized_email",
    "note_text",
    "postal_code",
    "raw_email",
    "zip",
    "zip_code",
    "zipcode",
    "zip_or_state",
}
UNSAFE_TRUE_KEYS = {
    "creates_outbound_records",
    "external_provider_called",
    "external_provider_enabled",
    "live_outbound_enabled",
    "outbound_record_created",
    "outreach_triggered",
}
UNSAFE_FALSE_KEYS = {
    "non_executing",
    "read_only",
    "validation_only",
}


class OperatorSmokeHttpResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status_code: int
    payload: Any = None
    text: str = ""


class OperatorSmokeEndpointResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    method: str = "GET"
    path: str
    url: str | None = None
    expected_status_code: int | None = 200
    status_code: int | None = None
    passed: bool = False
    skipped: bool = False
    duration_ms: int | None = None
    reason: str | None = None
    response_summary: dict[str, Any] = Field(default_factory=dict)
    unsafe_flags: list[str] = Field(default_factory=list)
    privacy_findings: list[str] = Field(default_factory=list)


class OperatorSmokeReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_version: str = REPORT_VERSION
    status: str
    passed: bool
    skipped: bool
    base_url: str | None = None
    protected_credentials_present: bool
    endpoint_count: int
    passed_count: int
    failed_count: int
    skipped_count: int
    failures: list[str] = Field(default_factory=list)
    endpoints: list[OperatorSmokeEndpointResult] = Field(default_factory=list)
    founding_access_endpoint_count: int = 0
    founding_access_authenticated_count: int = 0
    founding_access_denied_count: int = 0
    privacy_safe: bool = True
    privacy_findings: list[str] = Field(default_factory=list)
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False


@dataclass(frozen=True)
class OperatorSmokeConfig:
    base_url: str | None
    internal_key: str | None
    operator_email: str | None
    operator_name: str = "Operator Smoke"
    operator_role: str = "admin"
    activation_id: int | None = None
    outreach_run_id: int | None = None
    snapshot_id: int | None = None
    launch_interest_id: int | None = None
    evidence_snapshot_id: int | None = None
    release_candidate_bundle_id: int | None = None
    require_canary_delivery: bool = False
    require_canary_evidence: bool = False
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @property
    def normalized_base_url(self) -> str | None:
        if not self.base_url:
            return None
        return self.base_url.rstrip("/")

    @property
    def protected_credentials_present(self) -> bool:
        return bool(self.internal_key and self.operator_email and self.operator_role)

    def operator_headers(self) -> dict[str, str]:
        return {
            "x-otdzen-internal-key": self.internal_key or "",
            "x-otdzen-operator-email": self.operator_email or "",
            "x-otdzen-operator-name": self.operator_name or self.operator_email or "Operator Smoke",
            "x-otdzen-operator-role": self.operator_role or "admin",
        }


Transport = Callable[[str, Mapping[str, str], float], OperatorSmokeHttpResponse]


def _env_first(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return None


def _parse_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def config_from_env() -> OperatorSmokeConfig:
    return OperatorSmokeConfig(
        base_url=_env_first("OTDZEN_OPERATOR_SMOKE_BASE_URL", "OTDZEN_API_BASE_URL", "OTDZEN_API_URL"),
        internal_key=_env_first("OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY", "OTDZEN_API_INTERNAL_KEY"),
        operator_email=_env_first("OTDZEN_OPERATOR_SMOKE_EMAIL", "OTDZEN_OPERATOR_EMAIL"),
        operator_name=_env_first("OTDZEN_OPERATOR_SMOKE_NAME", "OTDZEN_OPERATOR_NAME") or "Operator Smoke",
        operator_role=_env_first("OTDZEN_OPERATOR_SMOKE_ROLE", "OTDZEN_OPERATOR_ROLE") or "admin",
        activation_id=_parse_optional_int(_env_first("OTDZEN_OPERATOR_SMOKE_ACTIVATION_ID")),
        outreach_run_id=_parse_optional_int(_env_first("OTDZEN_OPERATOR_SMOKE_OUTREACH_RUN_ID")),
        snapshot_id=_parse_optional_int(_env_first("OTDZEN_OPERATOR_SMOKE_SNAPSHOT_ID")),
        launch_interest_id=_parse_optional_int(_env_first("OTDZEN_OPERATOR_SMOKE_LAUNCH_INTEREST_ID")),
        evidence_snapshot_id=_parse_optional_int(_env_first("OTDZEN_OPERATOR_SMOKE_EVIDENCE_SNAPSHOT_ID")),
        release_candidate_bundle_id=_parse_optional_int(_env_first("OTDZEN_OPERATOR_SMOKE_RELEASE_CANDIDATE_BUNDLE_ID")),
        require_canary_delivery=_env_first(
            "OTDZEN_OPERATOR_SMOKE_REQUIRE_CANARY_DELIVERY"
        )
        in {"1", "true", "TRUE"},
        require_canary_evidence=_env_first("OTDZEN_OPERATOR_SMOKE_REQUIRE_CANARY_EVIDENCE") in {"1", "true", "TRUE"},
        timeout_seconds=float(_env_first("OTDZEN_OPERATOR_SMOKE_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS),
    )


def _path_with_query(path: str, params: Mapping[str, int | None]) -> str:
    query = urlencode({key: value for key, value in params.items() if value is not None})
    return f"{path}?{query}" if query else path


def _endpoint_specs(config: OperatorSmokeConfig) -> list[tuple[str, str, bool]]:
    canary_probe = (
        config.require_canary_delivery or config.require_canary_evidence
    )
    context_params = {
        "activation_id": config.activation_id,
        "outreach_run_id": (
            None if canary_probe else config.outreach_run_id
        ),
    }
    specs: list[tuple[str, str, bool]] = [
        ("health", "/health", False),
        ("messaging_health", "/api/admin/messaging/health", True),
        ("execution_provider_registry", "/api/admin/autopilot-execution-providers", True),
        ("approval_packets", "/api/admin/autopilot-execution-providers/approval-packets", True),
        (
            "approval_checklist_validations",
            "/api/admin/autopilot-execution-providers/approval-checklist-validations",
            True,
        ),
        ("pre_live_runbook", _path_with_query("/api/admin/autopilot-pre-live-runbook", context_params), True),
        (
            "pre_live_release_candidate_snapshots",
            _path_with_query("/api/admin/autopilot-pre-live-release-candidate-snapshots", context_params),
            True,
        ),
    ]
    drift_params = {
        "snapshot_id": config.snapshot_id,
        "activation_id": config.activation_id,
        "outreach_run_id": (
            None if canary_probe else config.outreach_run_id
        ),
    }
    if any(value is not None for value in drift_params.values()):
        specs.append(
            (
                "pre_live_release_candidate_snapshot_drift",
                _path_with_query(
                    "/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check",
                    drift_params,
                ),
                True,
            )
        )
    specs.extend(
        [
            ("launch_interest_summary", "/api/admin/launch-interest/summary", True),
            ("launch_interest_queue", "/api/admin/launch-interest?limit=5", True),
            ("launch_interest_evidence_snapshots", "/api/admin/launch-interest-evidence-snapshots", True),
            (
                "launch_interest_release_candidate_bundles",
                "/api/admin/launch-interest-release-candidate-bundles",
                True,
            ),
        ]
    )
    if config.launch_interest_id is not None:
        specs.append(("launch_interest_detail", f"/api/admin/launch-interest/{config.launch_interest_id}", True))
    if config.evidence_snapshot_id is not None:
        specs.append(
            (
                "launch_interest_evidence_snapshot_detail",
                f"/api/admin/launch-interest-evidence-snapshots/{config.evidence_snapshot_id}",
                True,
            )
        )
    if config.release_candidate_bundle_id is not None:
        specs.append(
            (
                "launch_interest_release_candidate_bundle_detail",
                f"/api/admin/launch-interest-release-candidate-bundles/{config.release_candidate_bundle_id}",
                True,
            )
        )
    if canary_probe:
        specs.append(
            (
                "canary_evidence",
                f"/api/admin/autopilot-outreach-runs/{config.outreach_run_id or 0}/evidence-pack",
                True,
            )
        )
    return specs


def _unauthenticated_denial_specs(config: OperatorSmokeConfig) -> list[tuple[str, str, bool]]:
    specs = [
        ("launch_interest_summary_unauthenticated_denied", "/api/admin/launch-interest/summary", False),
        ("launch_interest_queue_unauthenticated_denied", "/api/admin/launch-interest?limit=5", False),
        (
            "launch_interest_evidence_snapshots_unauthenticated_denied",
            "/api/admin/launch-interest-evidence-snapshots",
            False,
        ),
        (
            "launch_interest_release_candidate_bundles_unauthenticated_denied",
            "/api/admin/launch-interest-release-candidate-bundles",
            False,
        ),
    ]
    if config.evidence_snapshot_id is not None:
        specs.append(
            (
                "launch_interest_evidence_snapshot_detail_unauthenticated_denied",
                f"/api/admin/launch-interest-evidence-snapshots/{config.evidence_snapshot_id}",
                False,
            )
        )
    if config.launch_interest_id is not None:
        specs.append(
            (
                "launch_interest_detail_unauthenticated_denied",
                f"/api/admin/launch-interest/{config.launch_interest_id}",
                False,
            )
        )
    if config.release_candidate_bundle_id is not None:
        specs.append(
            (
                "launch_interest_release_candidate_bundle_detail_unauthenticated_denied",
                f"/api/admin/launch-interest-release-candidate-bundles/{config.release_candidate_bundle_id}",
                False,
            )
        )
    return specs


def _url_for(base_url: str, path: str) -> str:
    return f"{base_url}{path if path.startswith('/') else '/' + path}"


def _http_get(url: str, headers: Mapping[str, str], timeout_seconds: float) -> OperatorSmokeHttpResponse:
    request = Request(url=url, method="GET", headers=dict(headers))
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return OperatorSmokeHttpResponse(
                status_code=int(response.status),
                payload=_parse_json(raw),
                text=raw,
            )
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return OperatorSmokeHttpResponse(
            status_code=int(exc.code),
            payload=_parse_json(raw),
            text=raw,
        )


def _parse_json(raw: str) -> Any:
    if not raw.strip():
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _payload_summary(payload: Any) -> dict[str, Any]:
    if isinstance(payload, list):
        return {"type": "list", "count": len(payload)}
    if not isinstance(payload, dict):
        return {"type": type(payload).__name__}
    summary: dict[str, Any] = {"type": "object"}
    for key in (
        "status",
        "ready",
        "ready_for_go_review",
        "validation_only",
        "read_only",
        "non_executing",
        "drift_detected",
        "state_fingerprint_match",
    ):
        if key in payload:
            summary[key] = payload.get(key)
    for key in (
        "providers",
        "packets",
        "validations",
        "snapshots",
        "bundles",
        "submissions",
        "recent_submissions",
        "items",
        "blockers",
        "warnings",
    ):
        value = payload.get(key)
        if isinstance(value, list):
            summary[f"{key}_count"] = len(value)
    return summary


def _unsafe_flags(payload: Any, *, prefix: str = "$") -> list[str]:
    flags: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            path = f"{prefix}.{key}"
            if key in UNSAFE_TRUE_KEYS and value is True:
                flags.append(path)
            if key in UNSAFE_FALSE_KEYS and value is False:
                flags.append(path)
            flags.extend(_unsafe_flags(value, prefix=path))
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            flags.extend(_unsafe_flags(value, prefix=f"{prefix}[{index}]"))
    return flags


def _canary_evidence_failures(
    payload: Any,
    *,
    require_inbound: bool,
) -> list[str]:
    if not isinstance(payload, dict):
        return ["Canary evidence response is not an object."]
    dispatch = payload.get("dispatch_execution_summary") or {}
    delivery = payload.get("delivery_event_summary") or {}
    inbound = payload.get("inbound_round_trip_summary") or {}
    failures: list[str] = []
    if dispatch.get("live_dispatches") != 1:
        failures.append("Expected exactly one run-scoped live dispatch.")
    if dispatch.get("providers") != ["sendgrid"]:
        failures.append("Expected the canary dispatch provider to be sendgrid.")
    if int((delivery.get("event_types") or {}).get("delivered", 0)) < 1:
        failures.append("No delivered event is recorded for the canary run.")
    if int(delivery.get("signature_verified_count") or 0) < 1:
        failures.append("No signed delivery event is recorded for the canary run.")
    if require_inbound:
        if inbound.get("round_trip_complete") is not True:
            failures.append("Inbound reply-to-quote round trip is incomplete.")
        if not set(inbound.get("providers") or []).intersection(
            {"sendgrid", "imap"}
        ):
            failures.append(
                "Inbound evidence is not attributed to SendGrid Parse or IMAP."
            )
    return failures


def _privacy_findings(payload: Any, *, prefix: str = "$") -> list[str]:
    findings: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            key_text = str(key)
            normalized_key = key_text.lower()
            path = f"{prefix}.{key_text}"
            if normalized_key in FOUNDING_ACCESS_PRIVACY_FORBIDDEN_KEYS:
                findings.append(f"{path}: forbidden raw privacy field")
            if normalized_key in {"zip", "zip_code", "zipcode", "zip_or_state", "postal_code"} and isinstance(value, str):
                if value.strip().replace("-", "").isdigit() and len(value.strip().replace("-", "")) in {5, 9}:
                    findings.append(f"{path}: full ZIP value")
            if isinstance(value, str) and "@" in value and not normalized_key.startswith("masked_"):
                findings.append(f"{path}: possible raw email value")
            findings.extend(_privacy_findings(value, prefix=path))
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            findings.extend(_privacy_findings(value, prefix=f"{prefix}[{index}]"))
    return findings


def _skip_result(name: str, path: str, reason: str) -> OperatorSmokeEndpointResult:
    return OperatorSmokeEndpointResult(name=name, path=path, skipped=True, reason=reason)


def run_operator_smoke(
    config: OperatorSmokeConfig,
    *,
    transport: Transport | None = None,
) -> OperatorSmokeReport:
    base_url = config.normalized_base_url
    if not base_url:
        result = _skip_result("configuration", "", "Set OTDZEN_OPERATOR_SMOKE_BASE_URL to run smoke probes.")
        return OperatorSmokeReport(
            status="skipped",
            passed=True,
            skipped=True,
            base_url=None,
            protected_credentials_present=False,
            endpoint_count=1,
            passed_count=0,
            failed_count=0,
            skipped_count=1,
            endpoints=[result],
        )

    http_get = transport or _http_get
    headers = config.operator_headers() if config.protected_credentials_present else {}
    endpoints: list[OperatorSmokeEndpointResult] = []
    for name, path, protected in _endpoint_specs(config):
        if protected and not config.protected_credentials_present:
            endpoints.append(_skip_result(name, path, "Protected probe skipped because operator smoke credentials are missing."))
            continue
        url = _url_for(base_url, path)
        started = time.perf_counter()
        try:
            response = http_get(url, headers, config.timeout_seconds)
        except Exception as exc:  # pragma: no cover - exact network exception classes vary by runtime
            endpoints.append(
                OperatorSmokeEndpointResult(
                    name=name,
                    path=path,
                    url=url,
                    status_code=None,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    reason=f"Probe failed before receiving a response: {exc}",
                )
            )
            continue

        unsafe = _unsafe_flags(response.payload)
        if name == "approval_packets":
            unsafe = [
                path
                for path in unsafe
                if ".manifest_entry." not in path
            ]
        if name == "canary_evidence":
            unsafe = [
                path
                for path in unsafe
                if not path.endswith(".external_provider_called")
                and not path.startswith("$.dispatch_execution_summary.")
                and not path.startswith("$.audit_event_summary.")
                and not path.startswith("$.product_event_summary.")
            ]
        privacy = _privacy_findings(response.payload) if name in FOUNDING_ACCESS_ENDPOINT_NAMES else []
        canary_failures = (
            _canary_evidence_failures(
                response.payload,
                require_inbound=config.require_canary_evidence,
            )
            if name == "canary_evidence" and response.status_code == 200
            else []
        )
        passed = response.status_code == 200 and not unsafe and not privacy and not canary_failures
        reason = None
        if response.status_code != 200:
            reason = f"Expected HTTP 200, got HTTP {response.status_code}."
        elif unsafe:
            reason = "Unsafe side-effect flags were true in the response."
        elif privacy:
            reason = "Privacy-forbidden founding-access fields or raw contact/location values were present."
        elif canary_failures:
            reason = " ".join(canary_failures)
        endpoints.append(
            OperatorSmokeEndpointResult(
                name=name,
                path=path,
                url=url,
                status_code=response.status_code,
                passed=passed,
                duration_ms=int((time.perf_counter() - started) * 1000),
                reason=reason,
                response_summary=_payload_summary(response.payload),
                unsafe_flags=unsafe,
                privacy_findings=privacy,
            )
        )

    for name, path, _protected in _unauthenticated_denial_specs(config):
        url = _url_for(base_url, path)
        started = time.perf_counter()
        try:
            response = http_get(url, {}, config.timeout_seconds)
        except Exception as exc:  # pragma: no cover - exact network exception classes vary by runtime
            endpoints.append(
                OperatorSmokeEndpointResult(
                    name=name,
                    path=path,
                    url=url,
                    expected_status_code=403,
                    status_code=None,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    reason=f"Unauthenticated denial probe failed before receiving a response: {exc}",
                )
            )
            continue

        passed = response.status_code in {401, 403}
        endpoints.append(
            OperatorSmokeEndpointResult(
                name=name,
                path=path,
                url=url,
                expected_status_code=403,
                status_code=response.status_code,
                passed=passed,
                duration_ms=int((time.perf_counter() - started) * 1000),
                reason=None if passed else f"Expected unauthenticated HTTP 401 or 403, got HTTP {response.status_code}.",
                response_summary=_payload_summary(response.payload),
            )
        )

    failures = [
        f"{endpoint.name}: {endpoint.reason or 'failed'}"
        for endpoint in endpoints
        if not endpoint.passed and not endpoint.skipped
    ]
    privacy_findings = [
        f"{endpoint.name}: {finding}"
        for endpoint in endpoints
        for finding in endpoint.privacy_findings
    ]
    founding_access_authenticated_count = sum(
        1
        for endpoint in endpoints
        if endpoint.name in FOUNDING_ACCESS_ENDPOINT_NAMES and endpoint.passed
    )
    founding_access_denied_count = sum(
        1
        for endpoint in endpoints
        if endpoint.name.endswith("_unauthenticated_denied") and endpoint.passed
    )
    founding_access_endpoint_count = sum(
        1
        for endpoint in endpoints
        if endpoint.name in FOUNDING_ACCESS_ENDPOINT_NAMES or endpoint.name.endswith("_unauthenticated_denied")
    )
    protected_skipped = any(endpoint.skipped for endpoint in endpoints if endpoint.name != "configuration")
    failed_count = len(failures)
    passed_count = sum(1 for endpoint in endpoints if endpoint.passed)
    skipped_count = sum(1 for endpoint in endpoints if endpoint.skipped)
    status = "failed" if failed_count else "skipped" if protected_skipped else "passed"
    return OperatorSmokeReport(
        status=status,
        passed=failed_count == 0,
        skipped=status == "skipped",
        base_url=base_url,
        protected_credentials_present=config.protected_credentials_present,
        endpoint_count=len(endpoints),
        passed_count=passed_count,
        failed_count=failed_count,
        skipped_count=skipped_count,
        failures=failures,
        endpoints=endpoints,
        founding_access_endpoint_count=founding_access_endpoint_count,
        founding_access_authenticated_count=founding_access_authenticated_count,
        founding_access_denied_count=founding_access_denied_count,
        privacy_safe=not privacy_findings,
        privacy_findings=privacy_findings,
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run read-only operator-authenticated OTDZEN smoke probes.")
    parser.add_argument("--base-url", default=None, help="API base URL, for example https://api.otdzen.app")
    parser.add_argument("--internal-key", default=None, help="Internal API key; defaults to OTDZEN_API_INTERNAL_KEY")
    parser.add_argument("--operator-email", default=None, help="Operator email header value")
    parser.add_argument("--operator-name", default=None, help="Operator name header value")
    parser.add_argument("--operator-role", default=None, help="Operator role header value, default admin")
    parser.add_argument("--activation-id", type=int, default=None, help="Optional Autopilot activation id for contextual probes")
    parser.add_argument("--outreach-run-id", type=int, default=None, help="Optional Autopilot outreach run id for contextual probes")
    parser.add_argument("--snapshot-id", type=int, default=None, help="Optional pre-live RC snapshot id for drift check")
    parser.add_argument("--launch-interest-id", type=int, default=None, help="Optional launch-interest id for detail probes")
    parser.add_argument("--evidence-snapshot-id", type=int, default=None, help="Optional founding-access evidence snapshot id for detail probes")
    parser.add_argument("--release-candidate-bundle-id", type=int, default=None, help="Optional founding-access release-candidate bundle id for detail probes")
    parser.add_argument(
        "--require-canary-delivery",
        action="store_true",
        help="Require one signed SendGrid delivery for --outreach-run-id.",
    )
    parser.add_argument(
        "--require-canary-evidence",
        action="store_true",
        help="Require one signed SendGrid delivery plus an inbound parsed quote for --outreach-run-id.",
    )
    parser.add_argument("--timeout-seconds", type=float, default=None, help="HTTP timeout in seconds")
    parser.add_argument("--compact", action="store_true", help="Print compact JSON")
    parser.add_argument("--fail-on-skip", action="store_true", help="Return exit code 1 when protected probes are skipped")
    return parser


def _config_from_args(args: argparse.Namespace) -> OperatorSmokeConfig:
    env_config = config_from_env()
    return OperatorSmokeConfig(
        base_url=args.base_url or env_config.base_url,
        internal_key=args.internal_key or env_config.internal_key,
        operator_email=args.operator_email or env_config.operator_email,
        operator_name=args.operator_name or env_config.operator_name,
        operator_role=args.operator_role or env_config.operator_role,
        activation_id=args.activation_id if args.activation_id is not None else env_config.activation_id,
        outreach_run_id=args.outreach_run_id if args.outreach_run_id is not None else env_config.outreach_run_id,
        snapshot_id=args.snapshot_id if args.snapshot_id is not None else env_config.snapshot_id,
        launch_interest_id=args.launch_interest_id if args.launch_interest_id is not None else env_config.launch_interest_id,
        evidence_snapshot_id=args.evidence_snapshot_id if args.evidence_snapshot_id is not None else env_config.evidence_snapshot_id,
        release_candidate_bundle_id=(
            args.release_candidate_bundle_id
            if args.release_candidate_bundle_id is not None
            else env_config.release_candidate_bundle_id
        ),
        require_canary_delivery=(
            args.require_canary_delivery
            or env_config.require_canary_delivery
        ),
        require_canary_evidence=(
            args.require_canary_evidence
            or env_config.require_canary_evidence
        ),
        timeout_seconds=args.timeout_seconds if args.timeout_seconds is not None else env_config.timeout_seconds,
    )


def main() -> int:
    parser = _build_arg_parser()
    args = parser.parse_args()
    report = run_operator_smoke(_config_from_args(args))
    print(report.model_dump_json(indent=None if args.compact else 2))
    if report.failed_count > 0:
        return 1
    if args.fail_on_skip and report.skipped:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
