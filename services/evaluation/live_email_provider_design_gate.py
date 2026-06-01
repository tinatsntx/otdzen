from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.api.main import app
from services.orchestrator.execution_provider import (
    EXECUTION_PROVIDER_BLOCKED,
    EXECUTION_PROVIDER_NOOP,
    EXECUTION_PROVIDER_STATUS_BLOCKED,
    ExecutionProviderRequest,
    execute_execution_provider,
    validate_execution_provider_registry,
)
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_BLOCKED,
    EXECUTION_PROVIDER_APPROVAL_MANIFEST,
    get_execution_provider_approval_packet,
    list_execution_provider_approval_validations,
    list_execution_provider_manifest_entries,
)


REPO_ROOT = Path(__file__).resolve().parents[2]

LIVE_EMAIL_PROVIDERS = {"sendgrid", "private_email"}
LIVE_EMAIL_ADAPTER_KINDS = {"live_email_provider"}
EXPECTED_EMAIL_ROUTES: dict[str, set[str]] = {
    "/api/messages/{message_id}/send": {"POST"},
    "/api/conversations/{conversation_id}/send-next": {"POST"},
    "/api/webhooks/sendgrid/events": {"POST"},
    "/api/webhooks/sendgrid/inbound": {"POST"},
    "/api/webhooks/inbound-email": {"POST"},
    "/api/admin/messaging/health": {"GET"},
}
EXPECTED_ENV_EXAMPLE_EMAIL_KEYS = {
    "OTDZEN_COMMS_PROVIDER",
    "MAIL_FROM_EMAIL",
    "MAIL_FROM_NAME",
    "MAIL_REPLY_TO_EMAIL",
    "MAIL_REPLY_TO_NAME",
    "MAIL_ARCHIVE_MODE",
    "MAIL_APPEND_TO_SENT",
    "IMAP_SENT_FOLDER",
    "SENDGRID_API_KEY",
    "SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED",
    "SENDGRID_PARSE_ENABLED",
    "SENDGRID_PARSE_HOSTNAME",
    "SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_PARSE_ALLOW_UNSIGNED",
    "IMAP_INGEST_ENABLED",
    "IMAP_HOST",
    "IMAP_PORT",
    "IMAP_USERNAME",
    "IMAP_PASSWORD",
    "IMAP_MAILBOX",
    "IMAP_USE_TLS",
    "IMAP_POLL_SECONDS",
    "IMAP_INGEST_SEARCH_CRITERIA",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_USE_SSL",
    "SMTP_USE_STARTTLS",
    "SMTP_SENT_MAILBOX",
}
EXPECTED_RENDER_EMAIL_KEYS = {
    "OTDZEN_COMMS_PROVIDER",
    "MAIL_FROM_EMAIL",
    "MAIL_FROM_NAME",
    "MAIL_REPLY_TO_EMAIL",
    "MAIL_REPLY_TO_NAME",
    "MAIL_ARCHIVE_MODE",
    "MAIL_APPEND_TO_SENT",
    "IMAP_SENT_FOLDER",
    "SENDGRID_API_KEY",
    "SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED",
    "SENDGRID_PARSE_ENABLED",
    "SENDGRID_PARSE_HOSTNAME",
    "SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_PARSE_ALLOW_UNSIGNED",
    "IMAP_INGEST_ENABLED",
    "IMAP_HOST",
    "IMAP_PORT",
    "IMAP_USERNAME",
    "IMAP_PASSWORD",
    "IMAP_MAILBOX",
    "IMAP_USE_TLS",
    "IMAP_POLL_SECONDS",
    "IMAP_INGEST_SEARCH_CRITERIA",
    "OTDZEN_SMTP_HOST",
    "OTDZEN_SMTP_PORT",
    "OTDZEN_SMTP_USERNAME",
    "OTDZEN_SMTP_PASSWORD",
    "OTDZEN_SMTP_USE_SSL",
    "OTDZEN_SMTP_USE_STARTTLS",
    "OTDZEN_SMTP_FROM_EMAIL",
    "OTDZEN_SMTP_FROM_NAME",
}
SENSITIVE_RENDER_KEYS = {
    "SENDGRID_API_KEY",
    "SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY",
    "IMAP_PASSWORD",
    "OTDZEN_SMTP_PASSWORD",
    "OTDZEN_SMTP_USERNAME",
    "OTDZEN_SMTP_HOST",
    "OTDZEN_SMTP_PORT",
    "OTDZEN_SMTP_USE_SSL",
    "OTDZEN_SMTP_USE_STARTTLS",
    "OTDZEN_SMTP_FROM_EMAIL",
    "OTDZEN_SMTP_FROM_NAME",
}
SENSITIVE_EXAMPLE_KEYS = {
    "SENDGRID_API_KEY",
    "SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY",
    "IMAP_PASSWORD",
    "SMTP_PASSWORD",
    "OTDZEN_SMTP_PASSWORD",
}
CI_FORBIDDEN_LIVE_EMAIL_SECRET_MARKERS = {
    "SENDGRID_API_KEY",
    "SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY",
    "SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY",
    "SMTP_PASSWORD",
    "OTDZEN_SMTP_PASSWORD",
    "IMAP_PASSWORD",
}
REQUIRED_SENDGRID_PACKET_KEYS = {
    "buyer_scope_and_approval_gates",
    "policy_before_delivery",
    "email_deliverability_and_suppression",
    "draft_only_fallback",
}
REQUIRED_PRIVATE_EMAIL_PACKET_KEYS = {
    "buyer_scope_and_approval_gates",
    "policy_before_delivery",
    "mailbox_authorization_and_revocation",
    "inbound_thread_reconciliation",
}


@dataclass
class LiveEmailProviderDesignCheck:
    name: str
    passed: bool
    summary: str
    failures: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "summary": self.summary,
            "failures": self.failures,
            "details": self.details,
        }


@dataclass
class LiveEmailProviderDesignReport:
    passed: bool
    check_count: int
    checks: list[LiveEmailProviderDesignCheck]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_count": self.check_count,
            "checks": [check.to_payload() for check in self.checks],
        }


def evaluate_live_email_provider_design_gate(repo_root: Path | None = None) -> LiveEmailProviderDesignReport:
    root = repo_root or REPO_ROOT
    checks = [
        _run_check("email_runtime_surface", _check_email_runtime_surface, root),
        _run_check("email_route_and_policy_surface", _check_email_route_and_policy_surface, root),
        _run_check("configuration_and_secret_boundary", _check_configuration_and_secret_boundary, root),
        _run_check("autopilot_email_provider_boundary", _check_autopilot_email_provider_boundary, root),
        _run_check("design_gate_documentation", _check_design_gate_documentation, root),
    ]
    return LiveEmailProviderDesignReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _run_check(
    name: str,
    check_fn: Callable[[Path], LiveEmailProviderDesignCheck],
    repo_root: Path,
) -> LiveEmailProviderDesignCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - defensive report boundary
        return LiveEmailProviderDesignCheck(
            name=name,
            passed=False,
            summary=f"{name} raised {exc.__class__.__name__}",
            failures=[str(exc)],
        )


def _check_email_runtime_surface(repo_root: Path) -> LiveEmailProviderDesignCheck:
    failures: list[str] = []
    adapter = _read_text(repo_root / "services" / "messaging" / "adapter.py", failures)
    email_archive = _read_text(repo_root / "services" / "messaging" / "email_archive.py", failures)
    email_threading = _read_text(repo_root / "services" / "messaging" / "email_threading.py", failures)
    messaging_models = _read_text(repo_root / "services" / "messaging" / "models.py", failures)
    worker = _read_text(repo_root / "apps" / "worker" / "main.py", failures)

    for required in (
        "SENDGRID_MAIL_SEND_URL = \"https://api.sendgrid.com/v3/mail/send\"",
        "class SendGridProvider(CommsProviderBase):",
        "provider = \"sendgrid\"",
        "def verify_event_signature",
        "def verify_parse_signature",
        "async def send_outbound",
        "async def send_simple_email",
        "\"custom_args\": custom_args",
        "class PrivateEmailProvider(CommsProviderBase):",
        "provider = \"private_email\"",
        "def _append_to_sent_mailbox",
        "class StubEmailProvider(CommsProviderBase):",
        "archive_details=\"No production email was sent.\"",
        "class MessagingAdapter:",
        "def _active_provider",
        "if provider_name == \"sendgrid\":",
        "if provider_name == \"private_email\":",
    ):
        _expect(required in adapter, failures, f"messaging adapter missing live email runtime marker: {required}")

    for required in (
        "append_to_imap_mailbox",
        "imaplib.IMAP4_SSL",
        "client.append",
    ):
        _expect(required in email_archive, failures, f"email archive missing Sent/archive marker: {required}")

    for required in ("build_reference_chain", "canonical_message_id"):
        _expect(required in email_threading, failures, f"email threading missing marker: {required}")

    for required in (
        "class EmailArchiveConfig",
        "MAIL_ARCHIVE_MODE",
        "MAIL_APPEND_TO_SENT",
        "IMAP_SENT_FOLDER",
    ):
        _expect(required in messaging_models, failures, f"messaging models missing archive config marker: {required}")

    for required in (
        "run_imap_poll_iteration",
        "run_outbound_retry_iteration",
        "OTDZEN_WORKER_ENABLE_IMAP",
        "OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY",
    ):
        _expect(required in worker, failures, f"worker missing email loop marker: {required}")

    return LiveEmailProviderDesignCheck(
        name="email_runtime_surface",
        passed=not failures,
        summary="SendGrid, PrivateEmail, stub email, threading, and archive runtime surfaces remain present.",
        failures=failures,
    )


def _check_email_route_and_policy_surface(repo_root: Path) -> LiveEmailProviderDesignCheck:
    failures: list[str] = []
    routes = _collect_routes()
    for path, expected_methods in EXPECTED_EMAIL_ROUTES.items():
        actual_methods = routes.get(path)
        if actual_methods is None:
            failures.append(f"missing email route: {path}")
            continue
        for method in sorted(expected_methods - actual_methods):
            failures.append(f"{path} missing method: {method}")

    security = _read_text(repo_root / "services" / "api" / "security.py", failures)
    for required in (
        '"/api/webhooks/sendgrid/events"',
        '"/api/webhooks/sendgrid/inbound"',
    ):
        _expect(required in security, failures, f"security allowlist missing signed SendGrid webhook route: {required}")

    api_main = _read_text(repo_root / "services" / "api" / "main.py", failures)
    prepare_body = _extract_function_body(api_main, "prepare_outbound_message_via_policy")
    send_body = _extract_function_body(api_main, "send_message_via_policy")
    _expect(prepare_body, failures, "could not locate prepare_outbound_message_via_policy")
    _expect(send_body, failures, "could not locate send_message_via_policy")

    for required in (
        "policy_service.evaluate_outbound_message",
        "outbound_message_policy_checked",
        "message.delivery_status = \"draft\"",
        "message.policy_decision_json = decision_payload",
    ):
        _expect(required in prepare_body, failures, f"prepare policy path missing: {required}")
    _expect("send_outbound(" not in prepare_body, failures, "prepare policy path must not send provider email")

    policy_index = send_body.find("policy_service.evaluate_outbound_message")
    email_send_index = send_body.find("email_adapter.send_outbound")
    _expect(policy_index >= 0, failures, "send path missing policy evaluation")
    _expect(email_send_index >= 0, failures, "send path missing email adapter send")
    _expect(0 <= policy_index < email_send_index, failures, "email send must remain after policy evaluation")
    for required in (
        "event_type=\"policy.checked\"",
        "event_type=\"outbound_message_policy_checked\"",
        "EmailDeliveryEvent(",
        "message.delivery_status = \"queued\"",
    ):
        _expect(required in send_body, failures, f"send policy path missing: {required}")

    for required in (
        "@app.post(\"/api/webhooks/sendgrid/events\")",
        "async def process_sendgrid_events_webhook",
        "email_adapter.verify_event_signature",
        "EmailDeliveryEvent(",
        "@app.post(\"/api/webhooks/sendgrid/inbound\")",
        "async def process_sendgrid_inbound",
        "email_adapter.verify_parse_signature",
        "provider=\"sendgrid\"",
    ):
        _expect(required in api_main, failures, f"SendGrid webhook surface missing: {required}")

    return LiveEmailProviderDesignCheck(
        name="email_route_and_policy_surface",
        passed=not failures,
        summary="Email routes, signed SendGrid webhooks, and policy-before-delivery sequencing remain intact.",
        failures=failures,
        details={"routes": {path: sorted(routes.get(path, set())) for path in sorted(EXPECTED_EMAIL_ROUTES)}},
    )


def _check_configuration_and_secret_boundary(repo_root: Path) -> LiveEmailProviderDesignCheck:
    failures: list[str] = []
    env_example = _read_text(repo_root / ".env.example", failures)
    render_yaml = _read_text(repo_root / "render.yaml", failures)

    for key in sorted(EXPECTED_ENV_EXAMPLE_EMAIL_KEYS):
        _expect(f"{key}=" in env_example, failures, f".env.example missing email env key: {key}")
    for key in sorted(EXPECTED_RENDER_EMAIL_KEYS):
        _expect(f"- key: {key}" in render_yaml, failures, f"render.yaml missing email env key: {key}")

    _expect(
        "OTDZEN_COMMS_PROVIDER=sendgrid" in env_example,
        failures,
        ".env.example must keep SendGrid as the production-oriented configured provider",
    )
    render_provider_values = _render_env_values(render_yaml, "OTDZEN_COMMS_PROVIDER")
    _expect(render_provider_values, failures, "render.yaml has no OTDZEN_COMMS_PROVIDER values")
    for value in render_provider_values:
        _expect(value == "sendgrid", failures, f"render.yaml OTDZEN_COMMS_PROVIDER drifted to {value!r}")

    example_values = _env_example_values(env_example)
    for key in sorted(SENSITIVE_EXAMPLE_KEYS):
        _expect(
            example_values.get(key, "") == "",
            failures,
            f".env.example must not contain a value for sensitive email key: {key}",
        )

    render_blocks = _render_env_blocks(render_yaml)
    for key in sorted(SENSITIVE_RENDER_KEYS):
        matching_blocks = render_blocks.get(key, [])
        _expect(matching_blocks, failures, f"render.yaml missing sensitive email key block: {key}")
        for block in matching_blocks:
            _expect("sync: false" in block, failures, f"render.yaml must keep {key} as sync:false")
            _expect("value:" not in block, failures, f"render.yaml must not hard-code a value for {key}")

    ci_hits: dict[str, list[str]] = {}
    for relative_path in (".github/workflows/ci.yml", ".github/workflows/pre-live-release-gate.yml"):
        source = _read_text(repo_root / relative_path, failures)
        hits = sorted(marker for marker in CI_FORBIDDEN_LIVE_EMAIL_SECRET_MARKERS if marker in source)
        ci_hits[relative_path] = hits
        for marker in hits:
            failures.append(f"{relative_path} must not require live email provider secret: {marker}")

    return LiveEmailProviderDesignCheck(
        name="configuration_and_secret_boundary",
        passed=not failures,
        summary="Email provider configuration stays explicit while live email secrets remain out of examples and CI gates.",
        failures=failures,
        details={"render_provider_values": render_provider_values, "ci_secret_hits": ci_hits},
    )


def _check_autopilot_email_provider_boundary(repo_root: Path) -> LiveEmailProviderDesignCheck:
    del repo_root
    failures: list[str] = []
    registry_validation = validate_execution_provider_registry()
    _expect(registry_validation.get("passed") is True, failures, "execution provider registry validation must pass")
    _expect(
        registry_validation.get("approved_registered_provider_names") == [EXECUTION_PROVIDER_NOOP],
        failures,
        "only noop should remain approved for execution-provider registration",
    )
    _expect(LIVE_EMAIL_PROVIDERS.issubset(EXECUTION_PROVIDER_APPROVAL_MANIFEST), failures, "email providers missing from approval manifest")

    manifest_entries = {entry["name"]: entry for entry in list_execution_provider_manifest_entries()}
    blocked_results: dict[str, dict[str, Any]] = {}
    packet_keys: dict[str, list[str]] = {}
    validations = {validation["provider_name"]: validation for validation in list_execution_provider_approval_validations()}

    for provider_name in sorted(LIVE_EMAIL_PROVIDERS):
        entry = manifest_entries.get(provider_name) or {}
        _expect(entry.get("adapter_kind") in LIVE_EMAIL_ADAPTER_KINDS, failures, f"{provider_name} adapter kind drifted")
        _expect(
            entry.get("approval_status") == EXECUTION_PROVIDER_APPROVAL_BLOCKED,
            failures,
            f"{provider_name} must remain blocked_pending_review",
        )
        _expect(entry.get("registration_approved") is False, failures, f"{provider_name} must not be registration approved")
        _expect(entry.get("approved_channels") == [], failures, f"{provider_name} must not expose approved email channels")
        for flag in ("live_outbound_enabled", "external_provider_enabled", "creates_outbound_records"):
            _expect(entry.get(flag) is False, failures, f"{provider_name} manifest {flag} must stay false")

        packet = get_execution_provider_approval_packet(provider_name)
        _expect(packet is not None, failures, f"{provider_name} missing approval packet")
        if packet is not None:
            keys = [item.key for item in packet.required_evidence]
            packet_keys[provider_name] = keys
            required_keys = REQUIRED_SENDGRID_PACKET_KEYS if provider_name == "sendgrid" else REQUIRED_PRIVATE_EMAIL_PACKET_KEYS
            for key in sorted(required_keys):
                _expect(key in keys, failures, f"{provider_name} approval packet missing required evidence key: {key}")
            _expect(packet.read_only is True, failures, f"{provider_name} packet must stay read-only")
            _expect(packet.non_executing is True, failures, f"{provider_name} packet must stay non-executing")
            _expect(packet.live_outbound_enabled is False, failures, f"{provider_name} packet must not enable live outbound")
            _expect(packet.external_provider_enabled is False, failures, f"{provider_name} packet must not enable external provider")
            _expect(packet.creates_outbound_records is False, failures, f"{provider_name} packet must not create outbound records")

        validation = validations.get(provider_name) or {}
        validation_keys = {
            str(item.get("key"))
            for item in validation.get("required_evidence", [])
            if isinstance(item, dict)
        }
        for key in ("evaluation_ci_gate", "policy_middleware_regression_proof", "no_outbound_side_effect_regression"):
            _expect(key in validation_keys, failures, f"{provider_name} validation missing required proof: {key}")
        _expect(validation.get("approved_for_registration") is False, failures, f"{provider_name} validation must not approve registration")
        _expect(validation.get("live_outbound_enabled") is False, failures, f"{provider_name} validation live_outbound_enabled must stay false")
        _expect(validation.get("external_provider_called") is False, failures, f"{provider_name} validation must not call provider")
        _expect(validation.get("outbound_record_created") is False, failures, f"{provider_name} validation must not create outbound records")

        result = execute_execution_provider(
            ExecutionProviderRequest(
                provider_name=provider_name,
                target_envelope_id=1,
                channel="email",
                template_id="otdzen.live_email_provider_design_gate",
                template_version="v1",
                draft_fingerprint="live-email-provider-design-gate",
                policy_decision={"allowed": True},
                launch_eligibility_status="eligible",
            )
        ).to_payload()
        blocked_results[provider_name] = {
            "adapter": result.get("adapter"),
            "status": result.get("status"),
            "allowed": result.get("allowed"),
            "external_provider_called": result.get("external_provider_called"),
            "outbound_record_created": result.get("outbound_record_created"),
        }
        _expect(result.get("adapter") == EXECUTION_PROVIDER_BLOCKED, failures, f"{provider_name} adapter must be blocked")
        _expect(result.get("status") == EXECUTION_PROVIDER_STATUS_BLOCKED, failures, f"{provider_name} status must be blocked")
        _expect(result.get("allowed") is False, failures, f"{provider_name} execution-provider request must not be allowed")
        _expect(result.get("external_provider_called") is False, failures, f"{provider_name} must not call external provider")
        _expect(result.get("outbound_record_created") is False, failures, f"{provider_name} must not create outbound records")

    return LiveEmailProviderDesignCheck(
        name="autopilot_email_provider_boundary",
        passed=not failures,
        summary="SendGrid and PrivateEmail remain governance-only Autopilot providers with no live execution enablement.",
        failures=failures,
        details={"registry": registry_validation, "blocked_results": blocked_results, "packet_keys": packet_keys},
    )


def _check_design_gate_documentation(repo_root: Path) -> LiveEmailProviderDesignCheck:
    failures: list[str] = []
    gate_doc = _read_text(repo_root / "docs" / "live-email-provider-design-gate.md", failures)
    for required in (
        "# Live Email Provider Design Gate v1",
        "No provider enablement",
        "SendGrid",
        "PrivateEmail",
        "not approve Autopilot execution",
        "python -m services.evaluation.live_email_provider_design_gate",
        "pnpm audit:live-email-provider",
    ):
        _expect(required in gate_doc, failures, f"live email design gate doc missing: {required}")

    readme = _read_text(repo_root / "README.md", failures)
    for required in (
        "docs/live-email-provider-design-gate.md",
        "python -m services.evaluation.live_email_provider_design_gate",
        "pnpm audit:live-email-provider",
        "live email provider design gate",
    ):
        _expect(required in readme, failures, f"README missing live email design gate reference: {required}")

    demo = _read_text(repo_root / "docs" / "demo-readiness.md", failures)
    for required in (
        "Phase 4: live email provider design gate only, with no provider enablement.",
        "live email provider design gate",
    ):
        _expect(required in demo, failures, f"demo readiness missing live email design gate reference: {required}")

    channel_map = _read_text(repo_root / "docs" / "channel-runtime-preservation-map.md", failures)
    for required in (
        "docs/live-email-provider-design-gate.md",
        "python -m services.evaluation.live_email_provider_design_gate",
    ):
        _expect(required in channel_map, failures, f"channel runtime map missing live email gate reference: {required}")

    vertical_notes = _read_text(repo_root / "docs" / "vertical-slice-dev-notes.md", failures)
    _expect(
        "live email provider design gate" in vertical_notes,
        failures,
        "vertical-slice notes must mention the live email provider design gate",
    )

    return LiveEmailProviderDesignCheck(
        name="design_gate_documentation",
        passed=not failures,
        summary="Docs identify the Phase 4 live email provider design gate, commands, and no-enablement boundary.",
        failures=failures,
    )


def _collect_routes() -> dict[str, set[str]]:
    routes: dict[str, set[str]] = {}
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path:
            continue
        methods = set(getattr(route, "methods", None) or ())
        routes.setdefault(path, set()).update(methods)
    return routes


def _read_text(path: Path, failures: list[str]) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return ""


def _render_env_values(render_yaml: str, key: str) -> list[str]:
    values: list[str] = []
    for block in _render_env_blocks(render_yaml).get(key, []):
        match = re.search(r"(?m)^\s*value:\s*(.+?)\s*$", block)
        if match:
            values.append(match.group(1).strip().strip('"').strip("'").lower())
    return values


def _render_env_blocks(render_yaml: str) -> dict[str, list[str]]:
    blocks: dict[str, list[str]] = {}
    lines = render_yaml.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^\s*-\s+key:\s+([A-Za-z0-9_]+)\s*$", line)
        if not match:
            continue
        key = match.group(1)
        block_lines = [line]
        for candidate in lines[index + 1 :]:
            if re.match(r"^\s*-\s+key:\s+[A-Za-z0-9_]+\s*$", candidate):
                break
            block_lines.append(candidate)
        blocks.setdefault(key, []).append("\n".join(block_lines))
    return blocks


def _env_example_values(source: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in source.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _extract_function_body(source: str, function_name: str) -> str:
    match = re.search(rf"^(?:async\s+)?def {re.escape(function_name)}\(", source, flags=re.MULTILINE)
    if not match:
        return ""
    next_match = re.search(r"^(@app\.|(?:async\s+)?def \w+\()", source[match.end() :], flags=re.MULTILINE)
    end = match.end() + next_match.start() if next_match else len(source)
    return source[match.start() : end]


def _expect(condition: bool, failures: list[str], message: str) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run OTDZEN live email provider design gate.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_live_email_provider_design_gate(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
