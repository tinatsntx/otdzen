from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


REPORT_VERSION = "pre-live-release-gate-v1"
BASE_REQUIRED_CHECK_NAMES = [
    "alembic_upgrade",
    "backend_pytest",
    "quote_parser_eval",
    "closing_audit_eval",
    "autopilot_noop_eval",
    "autopilot_api_noop_eval",
    "channel_runtime_preservation_smoke",
    "live_email_provider_design_gate",
    "billing_checkout_boundary_gate",
    "public_launch_conversion_audit",
    "launch_readiness_audit",
    "web_lint",
    "web_build",
    "operator_smoke",
]
PRODUCTION_ONLY_REQUIRED_CHECK_NAMES = [
    "production_public_smoke",
]
REQUIRED_CHECK_NAMES = BASE_REQUIRED_CHECK_NAMES + PRODUCTION_ONLY_REQUIRED_CHECK_NAMES
SAFETY_CONFIRMATIONS = [
    "manual_workflow_dispatch_only",
    "founding_access_release_gate",
    "founding_access_operator_smoke",
    "no_provider_approval",
    "no_phase_5_provider_enablement",
    "live_email_provider_design_only",
    "no_outbound_records",
    "no_external_provider_calls",
    "no_dealer_contact",
    "no_email_sms_webform_voice_or_live_chat_send",
    "no_checkout_payment_or_billing",
    "operator_smoke_get_only",
    "operator_smoke_read_only_contract_enforced",
    "required_checks_fail_closed",
]


@dataclass(frozen=True)
class CheckResult:
    name: str
    command: str
    status: str
    exit_code: int | None = None
    duration_seconds: int | None = None
    required: bool = True
    log_path: str | None = None


@dataclass(frozen=True)
class OperatorSmokeSummary:
    present: bool
    status: str
    passed: bool
    skipped: bool
    protected_credentials_present: bool
    endpoint_count: int
    passed_count: int
    failed_count: int
    skipped_count: int
    failures: list[str] = field(default_factory=list)
    unsafe_flags: list[str] = field(default_factory=list)
    founding_access_endpoint_count: int = 0
    founding_access_authenticated_count: int = 0
    founding_access_denied_count: int = 0
    privacy_safe: bool = True
    privacy_findings: list[str] = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Expected object JSON in {path}")
    return data


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


def required_check_names_for_target(target: str) -> list[str]:
    if str(target).lower() == "production":
        return REQUIRED_CHECK_NAMES
    return BASE_REQUIRED_CHECK_NAMES


def record_check(args: argparse.Namespace) -> int:
    status = "passed" if args.exit_code == 0 else "failed"
    result = CheckResult(
        name=args.name,
        command=args.command,
        status=status,
        exit_code=args.exit_code,
        duration_seconds=args.duration_seconds,
        required=not args.optional,
        log_path=args.log_path,
    )
    _write_json(Path(args.output), asdict(result))
    return 0


def _load_checks(checks_dir: Path) -> list[CheckResult]:
    checks: list[CheckResult] = []
    if not checks_dir.exists():
        return checks
    for path in sorted(checks_dir.glob("*.json")):
        payload = _load_json(path)
        checks.append(
            CheckResult(
                name=str(payload["name"]),
                command=str(payload["command"]),
                status=str(payload["status"]),
                exit_code=payload.get("exit_code"),
                duration_seconds=payload.get("duration_seconds"),
                required=bool(payload.get("required", True)),
                log_path=payload.get("log_path"),
            )
        )
    return checks


def _summarize_operator_smoke(path: Path) -> OperatorSmokeSummary:
    if not path.exists():
        return OperatorSmokeSummary(
            present=False,
            status="missing",
            passed=False,
            skipped=False,
            protected_credentials_present=False,
            endpoint_count=0,
            passed_count=0,
            failed_count=0,
            skipped_count=0,
            failures=["Operator smoke report is missing."],
        )
    payload = _load_json(path)
    unsafe_flags: list[str] = []
    for endpoint in payload.get("endpoints", []):
        if isinstance(endpoint, dict):
            unsafe_flags.extend(str(flag) for flag in endpoint.get("unsafe_flags", []))
    return OperatorSmokeSummary(
        present=True,
        status=str(payload.get("status", "unknown")),
        passed=bool(payload.get("passed")),
        skipped=bool(payload.get("skipped")),
        protected_credentials_present=bool(payload.get("protected_credentials_present")),
        endpoint_count=int(payload.get("endpoint_count", 0)),
        passed_count=int(payload.get("passed_count", 0)),
        failed_count=int(payload.get("failed_count", 0)),
        skipped_count=int(payload.get("skipped_count", 0)),
        failures=[str(failure) for failure in payload.get("failures", [])],
        unsafe_flags=unsafe_flags,
        founding_access_endpoint_count=int(payload.get("founding_access_endpoint_count", 0)),
        founding_access_authenticated_count=int(payload.get("founding_access_authenticated_count", 0)),
        founding_access_denied_count=int(payload.get("founding_access_denied_count", 0)),
        privacy_safe=bool(payload.get("privacy_safe", True)),
        privacy_findings=[str(finding) for finding in payload.get("privacy_findings", [])],
    )


def build_report(args: argparse.Namespace) -> int:
    checks = _load_checks(Path(args.checks_dir))
    checks_by_name = {check.name: check for check in checks}
    required_check_names = required_check_names_for_target(str(args.target))
    missing_required_checks = [
        check_name
        for check_name in required_check_names
        if check_name not in checks_by_name
    ]
    smoke = _summarize_operator_smoke(Path(args.smoke_report))
    blockers: list[str] = []
    warnings: list[str] = []
    is_production = str(args.target).lower() == "production"

    for check_name in missing_required_checks:
        blockers.append(f"Required release gate check '{check_name}' did not produce a result artifact.")
    for check in checks:
        if check.required and check.status == "failed":
            blockers.append(f"{check.name} failed with exit code {check.exit_code}.")
    if not smoke.present:
        blockers.append("Operator smoke report is missing.")
    elif not smoke.passed:
        blockers.extend(smoke.failures or [f"Operator smoke status is {smoke.status}."])
    elif smoke.skipped:
        message = "Operator smoke skipped protected probes because base URL or credentials were missing."
        if is_production:
            blockers.append(f"Production {message[0].lower()}{message[1:]}")
        else:
            warnings.append(message)
    if smoke.unsafe_flags:
        blockers.append("Operator smoke reported unsafe live-provider, outbound side-effect, or read-only contract flags.")
    if not smoke.privacy_safe:
        blockers.append("Operator smoke reported founding-access privacy findings.")
    if smoke.present and smoke.passed and not smoke.skipped and smoke.founding_access_endpoint_count == 0:
        blockers.append("Operator smoke did not include founding-access protected endpoint probes.")
    if smoke.present and smoke.passed and not smoke.skipped and smoke.founding_access_authenticated_count == 0:
        blockers.append("Operator smoke did not prove authenticated founding-access access.")
    if smoke.present and smoke.passed and not smoke.skipped and smoke.founding_access_denied_count == 0:
        blockers.append("Operator smoke did not prove unauthenticated founding-access denial.")

    status_counts = {
        "passed": sum(1 for check in checks if check.status == "passed"),
        "failed": sum(1 for check in checks if check.status == "failed"),
        "skipped": sum(1 for check in checks if check.status == "skipped"),
        "total": len(checks),
    }
    if blockers:
        status = "failed"
    elif warnings or status_counts["skipped"] > 0:
        status = "passed_with_skips"
    else:
        status = "passed"

    report = {
        "report_version": REPORT_VERSION,
        "generated_at": _utc_now(),
        "target": args.target,
        "commit": args.commit,
        "ref": args.ref,
        "workflow_name": args.workflow_name,
        "run_id": args.run_id,
        "run_url": args.run_url,
        "status": status,
        "passed": status != "failed",
        "checks": [asdict(check) for check in checks],
        "check_counts": status_counts,
        "required_check_names": required_check_names,
        "missing_required_checks": missing_required_checks,
        "operator_smoke": asdict(smoke),
        "blockers": blockers,
        "warnings": warnings,
        "artifact_fields": [
            "commit",
            "ref",
            "target",
            "checks",
            "required_check_names",
            "missing_required_checks",
            "operator_smoke",
            "founding_access_smoke",
            "blockers",
            "warnings",
            "safety_confirmations",
        ],
        "founding_access_smoke": {
            "endpoint_count": smoke.founding_access_endpoint_count,
            "authenticated_count": smoke.founding_access_authenticated_count,
            "unauthenticated_denied_count": smoke.founding_access_denied_count,
            "privacy_safe": smoke.privacy_safe,
            "privacy_findings": smoke.privacy_findings,
        },
        "safety_confirmations": SAFETY_CONFIRMATIONS,
    }
    _write_json(Path(args.output), report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build pre-live release-gate artifacts.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    record = subparsers.add_parser("record-check", help="Write one check result JSON file.")
    record.add_argument("--name", required=True)
    record.add_argument("--command", required=True)
    record.add_argument("--exit-code", required=True, type=int)
    record.add_argument("--duration-seconds", required=True, type=int)
    record.add_argument("--log-path", required=True)
    record.add_argument("--output", required=True)
    record.add_argument("--optional", action="store_true")
    record.set_defaults(func=record_check)

    build = subparsers.add_parser("build-report", help="Build the release-gate report JSON.")
    build.add_argument("--checks-dir", required=True)
    build.add_argument("--smoke-report", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--target", default="production")
    build.add_argument("--commit", default="")
    build.add_argument("--ref", default="")
    build.add_argument("--workflow-name", default="Pre-Live Release Gate")
    build.add_argument("--run-id", default="")
    build.add_argument("--run-url", default="")
    build.set_defaults(func=build_report)
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
