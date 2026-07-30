from __future__ import annotations

import argparse
import json
import os
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from packages.core.enums import FinanceMode, RequestStatus
from packages.db.models import VehicleRequest
from services.messaging.templates import (
    render_contact_discovery_request,
    render_initial_quote_request,
    render_sms_contact_request,
)
from services.orchestrator.autopilot_execution_readiness import FINAL_OUTREACH_SIDE_EFFECT_MODELS
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    EXECUTION_PROVIDER_APPROVAL_BLOCKED,
    list_execution_provider_manifest_entries,
)


REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_PRICING_PACKAGES: dict[str, int] = {
    "free_quote_audit": 0,
    "deal_check_pass": 1900,
    "closing_shield_only": 2900,
    "autopilot_buy": 9900,
}
EXPECTED_LIVE_PROVIDER_NAMES = {"sendgrid", "private_email", "webform", "twilio_sms", "voice"}
CODE_ELIGIBLE_PROVIDER_CHANNELS = {
    "sendgrid": "email",
    "private_email": "email",
    "webform": "webform",
}
EXPECTED_SIDE_EFFECT_KEYS = {
    "conversations",
    "messages",
    "webforms",
    "sms_bridge_states",
    "masked_number_bindings",
    "voice_calls",
    "contact_discovery",
    "webchat_transcripts",
    "email_delivery_events",
}


@dataclass
class LaunchReadinessCheck:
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
class LaunchReadinessReport:
    passed: bool
    check_count: int
    checks: list[LaunchReadinessCheck]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_count": self.check_count,
            "checks": [check.to_payload() for check in self.checks],
        }


def evaluate_launch_readiness(repo_root: Path | None = None) -> LaunchReadinessReport:
    root = repo_root or REPO_ROOT
    checks = [
        _run_check("launch_pricing_source", _check_launch_pricing_source, root),
        _run_check("public_vdp_default", _check_public_vdp_default, root),
        _run_check("channel_preservation", _check_channel_preservation, root),
        _run_check("sms_opt_in_binding_gate", _check_sms_opt_in_binding_gate, root),
        _run_check("closing_shield_safety", _check_closing_shield_safety, root),
    ]
    return LaunchReadinessReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _run_check(
    name: str,
    check_fn: Callable[[Path], LaunchReadinessCheck],
    repo_root: Path,
) -> LaunchReadinessCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - defensive report boundary
        return LaunchReadinessCheck(
            name=name,
            passed=False,
            summary=f"{name} raised {exc.__class__.__name__}",
            failures=[str(exc)],
        )


def _check_launch_pricing_source(repo_root: Path) -> LaunchReadinessCheck:
    failures: list[str] = []
    pricing_path = repo_root / "packages" / "core" / "launch_pricing.json"
    pricing = _read_json(pricing_path, failures)
    if pricing:
        _expect(pricing.get("model") == "one_time_per_vehicle", failures, "launch pricing model must stay one_time_per_vehicle")
        _expect(pricing.get("headline") == "No subscription required.", failures, "headline drifted")
        _expect(pricing.get("subheadline") == "One car, one clear price.", failures, "subheadline drifted")
        assurances = set(pricing.get("assurances") or [])
        for assurance in (
            "No dealer kickbacks.",
            "Buyer-paid and dealer-independent.",
            "Nothing involving money, credit, title, trade, or signature happens without buyer approval.",
        ):
            _expect(assurance in assurances, failures, f"missing pricing assurance: {assurance}")
        packages = {item.get("id"): item for item in pricing.get("packages") or []}
        _expect(set(packages) == set(EXPECTED_PRICING_PACKAGES), failures, "public package ids changed")
        for package_id, price_cents in EXPECTED_PRICING_PACKAGES.items():
            package = packages.get(package_id) or {}
            _expect(package.get("price_cents") == price_cents, failures, f"{package_id} price_cents drifted")
            expected_availability = (
                "waitlist" if package_id == "autopilot_buy" else "available"
            )
            _expect(
                package.get("availability") == expected_availability,
                failures,
                f"{package_id} availability must be {expected_availability}",
            )
        add_ons = {item.get("id"): item for item in pricing.get("optional_add_ons") or []}
        complex_add_on = add_ons.get("complex_deal_add_on") or {}
        _expect(complex_add_on.get("price_cents") == 4900, failures, "complex_deal_add_on price_cents drifted")
        _expect(complex_add_on.get("availability") == "later", failures, "complex_deal_add_on must remain later")
        _expect(
            "subscription_tier" in str(pricing.get("compatibility_note") or ""),
            failures,
            "compatibility note must mention subscription_tier as legacy entitlement only",
        )

    launch_pricing_ts = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "launch-pricing.ts", failures)
    _expect("packages/core/launch_pricing.json" in launch_pricing_ts, failures, "web launch-pricing bridge must import canonical JSON")
    _expect("availability !== \"later\"" in launch_pricing_ts, failures, "public packages must filter out later-only packages")

    public_consumers = [
        repo_root / "apps" / "web" / "src" / "app" / "page.tsx",
        repo_root / "apps" / "web" / "src" / "lib" / "structured-data.ts",
    ]
    forbidden_public_copy = (
        "$19/mo",
        "$19/month",
        "MEMBERSHIP_PLANS",
        "subscription_tier",
        "Pro plan",
        "Concierge plan",
    )
    for path in public_consumers:
        source = _read_text(path, failures)
        _expect("@/lib/launch-pricing" in source, failures, f"{path.name} must consume the launch-pricing bridge")
        for forbidden in forbidden_public_copy:
            _expect(forbidden not in source, failures, f"{path.name} contains subscription-first public copy: {forbidden}")

    return LaunchReadinessCheck(
        name="launch_pricing_source",
        passed=not failures,
        summary="Launch pricing stays JSON-driven and subscription-first public copy is absent.",
        failures=failures,
        details={"expected_package_prices": EXPECTED_PRICING_PACKAGES},
    )


def _check_public_vdp_default(repo_root: Path) -> LaunchReadinessCheck:
    failures: list[str] = []
    env_example = _read_text(repo_root / ".env.example", failures)
    _expect("INVENTORY_ENABLE_PUBLIC_VDP=false" in env_example, failures, ".env.example must keep public VDP disabled")

    render_yaml = _read_text(repo_root / "render.yaml", failures)
    render_values = _render_env_values(render_yaml, "INVENTORY_ENABLE_PUBLIC_VDP")
    _expect(len(render_values) >= 2, failures, "render.yaml must define INVENTORY_ENABLE_PUBLIC_VDP for API and worker")
    _expect(all(value == "false" for value in render_values), failures, "render.yaml must set INVENTORY_ENABLE_PUBLIC_VDP to false")

    sourcing = _read_text(repo_root / "services" / "inventory" / "sourcing.py", failures)
    for required in (
        'truthy_env("INVENTORY_ENABLE_PUBLIC_VDP", False)',
        "return []",
        '"public_vdp" in (policy.allowed_ingestion_methods or [])',
        'policy.terms_review_status == "approved"',
        'policy.robots_status in {"allowed", "not_applicable"}',
    ):
        _expect(required in sourcing, failures, f"inventory sourcing missing public VDP guard: {required}")

    return LaunchReadinessCheck(
        name="public_vdp_default",
        passed=not failures,
        summary="Public VDP ingestion remains disabled by default and allowlist-gated.",
        failures=failures,
        details={"render_values": render_values},
    )


def _check_channel_preservation(repo_root: Path) -> LaunchReadinessCheck:
    failures: list[str] = []
    actual_side_effect_keys = set(FINAL_OUTREACH_SIDE_EFFECT_MODELS)
    _expect(
        actual_side_effect_keys == EXPECTED_SIDE_EFFECT_KEYS,
        failures,
        "final outreach side-effect counter coverage drifted",
    )

    manifest_entries = {entry["name"]: entry for entry in list_execution_provider_manifest_entries()}
    _expect(EXPECTED_LIVE_PROVIDER_NAMES.issubset(manifest_entries), failures, "live provider manifest entries missing")
    for provider_name in EXPECTED_LIVE_PROVIDER_NAMES:
        entry = manifest_entries.get(provider_name) or {}
        approved_channel = CODE_ELIGIBLE_PROVIDER_CHANNELS.get(provider_name)
        if approved_channel is not None:
            _expect(
                entry.get("approval_status")
                == EXECUTION_PROVIDER_APPROVAL_APPROVED,
                failures,
                f"{provider_name} must be code-eligible",
            )
            _expect(
                entry.get("registration_approved") is True,
                failures,
                f"{provider_name} must be manifest approved",
            )
            _expect(
                entry.get("approved_channels") == [approved_channel],
                failures,
                f"{provider_name} approved channel drifted",
            )
        else:
            _expect(
                entry.get("approval_status")
                == EXECUTION_PROVIDER_APPROVAL_BLOCKED,
                failures,
                f"{provider_name} must remain blocked_pending_review",
            )
            _expect(
                entry.get("registration_approved") is False,
                failures,
                f"{provider_name} must not be registration approved",
            )
            _expect(
                entry.get("approved_channels") == [],
                failures,
                f"{provider_name} must not expose approved live channels",
            )

    render_yaml = _read_text(repo_root / "render.yaml", failures)
    for env_key in (
        "OTDZEN_SMS_OUTBOUND_ENABLED",
        "TWILIO_VOICE_ENABLED",
        "TWILIO_CONVERSATION_RELAY_ENABLED",
        "IMAP_INGEST_ENABLED",
        "SENDGRID_PARSE_ENABLED",
        "OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK",
        "OTDZEN_ENABLE_WEBCHAT_REP_CHAT",
    ):
        _expect(env_key in render_yaml, failures, f"render.yaml no longer exposes channel env surface: {env_key}")

    preservation_doc = _read_text(repo_root / "docs" / "channel-runtime-preservation-map.md", failures)
    for surface in ("SMS bridge", "Voice", "Live chat and contact discovery", "Production email", "Dealer webforms"):
        _expect(surface in preservation_doc, failures, f"channel preservation map missing surface: {surface}")

    return LaunchReadinessCheck(
        name="channel_preservation",
        passed=not failures,
        summary="Existing channel surfaces remain represented; Wave 2 adapters are code-eligible while SMS and voice stay blocked.",
        failures=failures,
        details={
            "side_effect_keys": sorted(actual_side_effect_keys),
            "live_provider_names": sorted(EXPECTED_LIVE_PROVIDER_NAMES),
        },
    )


def _check_sms_opt_in_binding_gate(repo_root: Path) -> LaunchReadinessCheck:
    failures: list[str] = []
    with _temporary_env(
        {
            "OTDZEN_DEALER_SMS_OPT_IN_NUMBER": "+14695574929",
            "TWILIO_PHONE_NUMBER": "+14695574929",
            "TWILIO_MASKED_NUMBER_POOL": "+14695574929",
        }
    ):
        request = _sample_vehicle_request()
        rendered_email = render_initial_quote_request(request)
        rendered_discovery = render_contact_discovery_request(request)
        for label, body_text in {
            "initial quote request": rendered_email.body_text,
            "contact discovery request": rendered_discovery.body_text,
        }.items():
            normalized = body_text.lower()
            _expect("text quote" not in normalized, failures, f"{label} must not advertise SMS opt-in")
            _expect("reply stop" not in normalized, failures, f"{label} must not include SMS opt-out copy")

        sms_rendered = render_sms_contact_request(request)
        sms_normalized = sms_rendered.body_text.lower()
        _expect("thanks for opting in" in sms_normalized, failures, "SMS bridge template must remain opt-in scoped")
        _expect("reply stop" in sms_normalized, failures, "SMS bridge template must retain STOP handling")

    templates_source = _read_text(repo_root / "services" / "messaging" / "templates.py", failures)
    unsafe_call_count = templates_source.count("dealer_sms_opt_in_instruction(") - templates_source.count(
        "def dealer_sms_opt_in_instruction("
    )
    _expect(unsafe_call_count == 0, failures, "dealer_sms_opt_in_instruction must not be called by email/chat templates")

    sourcing = _read_text(repo_root / "services" / "orchestrator" / "sourcing.py", failures)
    binding_index = sourcing.find("allocate_masked_number_binding(")
    opt_in_index = sourcing.find('delivery_status="opt_in_required"')
    _expect(binding_index >= 0, failures, "SMS bootstrap must allocate a MaskedNumberBinding")
    _expect(opt_in_index >= 0, failures, "SMS bootstrap must create opt_in_required draft")
    _expect(
        0 <= binding_index < opt_in_index,
        failures,
        "SMS opt-in draft must be created only after MaskedNumberBinding allocation",
    )
    for required in (
        '"sms_bridge_requires_dealer_opt_in": True',
        '"dealer_sms_opt_in_keyword": "QUOTE"',
        "existing_conversation.masked_number_binding_id = binding.id",
    ):
        _expect(required in sourcing, failures, f"SMS bootstrap missing binding/opt-in metadata: {required}")

    return LaunchReadinessCheck(
        name="sms_opt_in_binding_gate",
        passed=not failures,
        summary="Dealer-facing email/chat copy does not advertise SMS opt-in; SMS bridge remains binding-backed.",
        failures=failures,
    )


def _check_closing_shield_safety(repo_root: Path) -> LaunchReadinessCheck:
    failures: list[str] = []
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    closing_audit_model = _extract_class_body(models, "ClosingAudit")
    closing_drift_model = _extract_class_body(models, "ClosingDriftItem")
    _expect("buyer_id = Column" in closing_audit_model, failures, "ClosingAudit must remain buyer scoped")
    _expect("vehicle_request_id = Column" in closing_audit_model, failures, "ClosingAudit must remain request scoped")
    _expect("blob_bytes" not in closing_audit_model, failures, "ClosingAudit must not store raw document blobs")
    _expect("raw_text = Column" not in closing_audit_model, failures, "ClosingAudit must not store raw document text")
    _expect("blob_bytes" not in closing_drift_model, failures, "ClosingDriftItem must not store raw document blobs")
    _expect("evidence_text = Column" in closing_drift_model, failures, "ClosingDriftItem must keep snippet-level evidence")

    api_main = _read_text(repo_root / "services" / "api" / "main.py", failures)
    _expect('exclude={"blob_bytes"}' in api_main, failures, "Artifact serialization must exclude blob_bytes")

    acknowledge_body = _extract_function_body(api_main, "acknowledge_closing_audit")
    for required in (
        "acknowledgeable_items = [item for item in drift_items if not item.requires_approval]",
        "Approval-required closing findings cannot be acknowledged here.",
        "closing_audit.acknowledged_at = now",
    ):
        _expect(required in acknowledge_body, failures, f"closing acknowledgement missing invariant: {required}")
    for forbidden in ("GateStatus.APPROVED", "GateStatus.REJECTED", ".status = GateStatus", "approval_gate.resolved"):
        _expect(forbidden not in acknowledge_body, failures, f"closing acknowledgement must not resolve gates: {forbidden}")

    clarification_body = _extract_function_body(api_main, "request_closing_audit_clarification")
    for required in (
        'provider="stub"',
        'delivery_status="draft"',
        "prepare_outbound_message_via_policy(",
        'event_type="closing_audit.policy_checked"',
        '"prepared_by": "closing_audit_clarification"',
    ):
        _expect(required in clarification_body, failures, f"closing clarification missing draft/policy invariant: {required}")

    return LaunchReadinessCheck(
        name="closing_shield_safety",
        passed=not failures,
        summary="Closing Shield remains durable, buyer-scoped, draft/policy checked, and acknowledgement-safe.",
        failures=failures,
    )


def _sample_vehicle_request() -> VehicleRequest:
    return VehicleRequest(
        id=1,
        buyer_id=1,
        purchase_state="TX",
        search_city="Dallas",
        make="Toyota",
        model="Camry",
        trim="SE",
        year_range="2026",
        drivetrain="FWD",
        msrp_cap=36000,
        target_otd=34500,
        walk_away_otd=35800,
        finance_mode=FinanceMode.CASH,
        radius_miles=75,
        status=RequestStatus.AWAITING_QUOTES,
    )


def _read_json(path: Path, failures: list[str]) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return None
    except json.JSONDecodeError as exc:
        failures.append(f"invalid JSON in {path}: {exc}")
        return None
    if not isinstance(payload, dict):
        failures.append(f"expected JSON object in {path}")
        return None
    return payload


def _read_text(path: Path, failures: list[str]) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return ""


def _render_env_values(render_yaml: str, key: str) -> list[str]:
    values: list[str] = []
    lines = render_yaml.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != f"- key: {key}":
            continue
        for candidate in lines[index + 1 : index + 8]:
            stripped = candidate.strip()
            if stripped.startswith("- key:"):
                break
            if stripped.startswith("value:"):
                raw_value = stripped.removeprefix("value:").strip()
                values.append(raw_value.strip('"').strip("'").lower())
                break
    return values


def _extract_class_body(source: str, class_name: str) -> str:
    match = re.search(rf"^class {re.escape(class_name)}\([^)]*\):", source, flags=re.MULTILINE)
    if not match:
        return ""
    next_match = re.search(r"^class \w+\([^)]*\):", source[match.end() :], flags=re.MULTILINE)
    end = match.end() + next_match.start() if next_match else len(source)
    return source[match.start() : end]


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


@contextmanager
def _temporary_env(values: dict[str, str]) -> Iterator[None]:
    original = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            os.environ[key] = value
        yield
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def main() -> int:
    parser = argparse.ArgumentParser(description="Run OTDZEN launch readiness guardrail audit.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_launch_readiness(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
