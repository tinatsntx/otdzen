from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from packages.db.models import (
    AutomationRecoveryAction,
    ContactDiscoveryAttempt,
    ContactEvidence,
    Conversation,
    Dealer,
    DealerContactPoint,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    OutreachHook,
    RouteStrategy,
    SmsBridgeState,
    SourcingJob,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
    WebformRecipe,
)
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
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    EXECUTION_PROVIDER_APPROVAL_BLOCKED,
    EXECUTION_PROVIDER_APPROVAL_MANIFEST,
    list_execution_provider_manifest_entries,
)


REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_MODEL_COLUMNS: dict[type[Any], set[str]] = {
    AutomationRecoveryAction: {
        "vehicle_request_id",
        "channel",
        "action_type",
        "status",
        "plan_json",
        "policy_decision_json",
        "result_json",
    },
    ContactEvidence: {
        "conversation_id",
        "dealer_contact_point_id",
        "contact_discovery_attempt_id",
        "webform_attempt_id",
        "artifact_id",
        "evidence_type",
        "payload_json",
    },
    Dealer: {
        "rooftop_name",
        "franchise_brand",
        "primary_domain",
        "contact_email",
        "active",
        "do_not_call",
        "suppress_voice",
    },
    DealerContactPoint: {
        "dealer_id",
        "channel",
        "contact_value",
        "endpoint_url",
        "route_priority",
        "discovery_source",
        "is_active",
    },
    Conversation: {
        "buyer_id",
        "dealer_id",
        "vehicle_request_id",
        "channel_strategy",
        "preferred_record_channel",
        "masked_number_binding_id",
        "policy_snapshot_json",
    },
    Message: {
        "conversation_id",
        "buyer_id",
        "provider",
        "direction",
        "channel",
        "delivery_status",
        "policy_decision_json",
        "requires_buyer_approval",
    },
    OutreachHook: {
        "vehicle_request_id",
        "dealer_id",
        "conversation_id",
        "inventory_snapshot_id",
        "market_comparable_set_id",
        "hook_type",
        "claim_level",
        "policy_decision_id",
        "status",
    },
    RouteStrategy: {
        "conversation_id",
        "dealer_id",
        "selected_contact_point_id",
        "channel",
        "strategy_type",
        "score",
        "rationale_json",
        "policy_status",
    },
    SourcingJob: {
        "vehicle_request_id",
        "status",
        "source_plan_json",
        "started_at",
        "completed_at",
        "error_message",
    },
    WebformRecipe: {"dealer_id", "dealer_domain", "form_url", "version_label", "recipe_json", "active"},
    WebformAttempt: {
        "conversation_id",
        "dealer_id",
        "provider",
        "status",
        "request_payload_json",
        "result_json",
    },
    MaskedNumberBinding: {
        "conversation_id",
        "dealer_id",
        "buyer_id",
        "provider",
        "phone_number",
        "external_number",
        "status",
        "metadata_json",
    },
    SmsBridgeState: {
        "conversation_id",
        "masked_number_binding_id",
        "state",
        "dealer_phone",
        "opt_out_at",
        "handoff_completed_at",
        "metadata_json",
    },
    VoiceCallAttempt: {
        "conversation_id",
        "dealer_id",
        "vehicle_request_id",
        "provider",
        "status",
        "call_result",
        "transcript_text",
        "structured_result_json",
    },
    ContactDiscoveryAttempt: {
        "buyer_id",
        "vehicle_request_id",
        "dealer_id",
        "discovery_channel",
        "status",
        "artifact_bundle_id",
        "trust_score",
        "metrics_json",
    },
    WebchatTranscript: {
        "contact_discovery_attempt_id",
        "conversation_role",
        "sequence_no",
        "message_text",
        "extracted_emails_json",
        "metadata_json",
    },
    EmailDeliveryEvent: {
        "message_id",
        "provider",
        "event_type",
        "provider_event_id",
        "payload_json",
    },
}

EXPECTED_ROUTES: dict[str, set[str]] = {
    "/api/webhooks/sendgrid/events": {"POST"},
    "/api/webhooks/sendgrid/inbound": {"POST"},
    "/api/webhooks/inbound-email": {"POST"},
    "/api/vehicle-requests/{request_id}/sourcing-jobs": {"POST"},
    "/api/conversations/bootstrap-with-inventory-hook": {"POST"},
    "/api/conversations/{conversation_id}/send-next": {"POST"},
    "/api/admin/webform-recipes": {"GET", "POST"},
    "/api/conversations/{conversation_id}/webform/prepare": {"POST"},
    "/api/conversations/{conversation_id}/webform/submit": {"POST"},
    "/api/webform-attempts/{attempt_id}": {"GET"},
    "/twilio/sms/inbound": {"POST"},
    "/api/webhooks/twilio/sms/inbound": {"POST"},
    "/twilio/sms/status": {"POST"},
    "/api/webhooks/twilio/sms/status": {"POST"},
    "/twilio/sms/fallback": {"POST"},
    "/api/conversations/{conversation_id}/masked-number/allocate": {"POST"},
    "/api/conversations/{conversation_id}/masked-number/release": {"POST"},
    "/api/conversations/{conversation_id}/sms-bridge": {"GET"},
    "/api/admin/voice/calls": {"GET", "POST"},
    "/api/admin/voice/calls/{call_id}": {"GET"},
    "/api/admin/voice/calls/{call_id}/cancel": {"POST"},
    "/twilio/voice/inbound": {"POST"},
    "/twilio/voice/outbound/twiml": {"POST"},
    "/twilio/voice/outbound/action": {"POST"},
    "/twilio/voice/status": {"POST"},
    "/twilio/voice/fallback": {"POST"},
    "/twilio/voice/amd": {"POST"},
    "/voice/ai": {"POST"},
    "/twilio/voice/ai": {"POST"},
    "/voice/conversation-relay/action": {"POST"},
    "/twilio/voice/conversation-relay/action": {"POST"},
    "/ws/twilio/conversation-relay": {"WEBSOCKET"},
    "/twilio/voice/relay": {"WEBSOCKET"},
    "/api/admin/contact-discovery/metrics": {"GET"},
    "/api/contact-discovery/dealers/{dealer_id}/run": {"POST"},
    "/api/contact-discovery/{attempt_id}": {"GET"},
    "/api/contact-discovery/{attempt_id}/artifacts": {"GET"},
    "/api/contact-discovery/{attempt_id}/transcript": {"GET"},
    "/api/contact-discovery/{attempt_id}/bootstrap-email": {"POST"},
    "/api/contact-discovery/{attempt_id}/retry": {"POST"},
    "/api/vehicle-requests/{request_id}/automation-health": {"GET"},
    "/api/admin/automation-health": {"GET"},
    "/api/admin/automation-health/recovery-plan": {"POST"},
    "/api/admin/automation-health/recovery-actions": {"GET", "POST"},
    "/api/admin/autopilot-execution-providers": {"GET"},
    "/api/admin/autopilot-execution-providers/validate": {"POST"},
    "/api/admin/autopilot-execution-providers/approval-checklist-validations": {"GET"},
    "/api/admin/autopilot-execution-providers/approval-evidence": {"GET", "POST"},
    "/api/admin/autopilot-execution-providers/approval-packets": {"GET"},
    "/api/admin/autopilot-execution-providers/approval-packets/{provider_name}": {"GET"},
    "/api/admin/autopilot-execution-providers/approval-packets/{provider_name}/validation": {"GET"},
    "/api/admin/autopilot-pre-live-runbook": {"GET"},
    "/api/admin/autopilot-outreach-runs/{run_id}/noop-execution": {"GET"},
    "/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run": {"POST"},
}

REQUIRED_RENDER_ENV_VALUES: dict[str, set[str]] = {
    "OTDZEN_COMMS_PROVIDER": {"sendgrid"},
    "OTDZEN_SMS_OUTBOUND_ENABLED": {"false"},
    "TWILIO_VOICE_ENABLED": {"true"},
    "TWILIO_CONVERSATION_RELAY_ENABLED": {"true"},
    "OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK": {"true"},
    "OTDZEN_ENABLE_WEBCHAT_REP_CHAT": {"true"},
    "OTDZEN_CONTACT_DISCOVERY_KILL_SWITCH": {"false"},
}

REQUIRED_ENV_KEYS = {
    "OTDZEN_COMMS_PROVIDER",
    "SENDGRID_PARSE_ENABLED",
    "MAIL_ARCHIVE_MODE",
    "MAIL_APPEND_TO_SENT",
    "IMAP_INGEST_ENABLED",
    "OTDZEN_SMS_OUTBOUND_ENABLED",
    "TWILIO_VOICE_ENABLED",
    "TWILIO_CONVERSATION_RELAY_ENABLED",
    "OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK",
    "OTDZEN_ENABLE_WEBCHAT_REP_CHAT",
    "OTDZEN_CONTACT_DISCOVERY_KILL_SWITCH",
    "OTDZEN_WORKER_ENABLE_CONTACT_DISCOVERY",
    "VOICE_ENABLE_TRANSCRIPT_LOGGING",
    "OTDZEN_AI_VOICE_RECORD_CALLS",
    "OTDZEN_AI_VOICE_BUSINESS_HOURS_ONLY",
}

LIVE_PROVIDER_NAMES = {"sendgrid", "private_email", "webform", "twilio_sms", "voice"}
CODE_ELIGIBLE_PROVIDER_CHANNELS = {
    "sendgrid": "email",
    "private_email": "email",
    "webform": "webform",
}

PRESERVED_CHANNEL_SURFACES: dict[str, dict[str, tuple[str, ...] | str]] = {
    "dealer_outreach_and_inventory_sourcing": {
        "summary": "Dealer sourcing, contact routing, and inventory-backed outreach hooks remain available behind request access and policy checks.",
        "models": (
            "Dealer",
            "DealerContactPoint",
            "RouteStrategy",
            "SourcingJob",
            "OutreachHook",
            "Conversation",
            "Message",
        ),
        "routes": (
            "/api/vehicle-requests/{request_id}/sourcing-jobs",
            "/api/conversations/bootstrap-with-inventory-hook",
        ),
        "source_files": (
            "services/orchestrator/sourcing.py",
            "services/messaging/inventory_hooks.py",
            "services/api/main.py",
        ),
    },
    "dealer_conversations_and_messages": {
        "summary": "Buyer-scoped dealer conversation and message persistence remains available behind policy gates.",
        "models": ("Conversation", "Message", "EmailDeliveryEvent", "ContactEvidence"),
        "routes": ("/api/conversations/{conversation_id}/send-next",),
        "source_files": (
            "packages/db/models.py",
            "packages/schemas/core.py",
            "services/api/main.py",
        ),
    },
    "production_email": {
        "summary": "SendGrid and PrivateEmail runtime surfaces, inbound parsing, events, threading, and archive behavior remain present.",
        "models": ("Message", "EmailDeliveryEvent"),
        "routes": (
            "/api/webhooks/sendgrid/events",
            "/api/webhooks/sendgrid/inbound",
            "/api/webhooks/inbound-email",
        ),
        "source_files": (
            "services/messaging/adapter.py",
            "services/messaging/email_archive.py",
            "services/messaging/email_threading.py",
        ),
    },
    "dealer_webforms": {
        "summary": "Prepared and executable dealer webform attempts remain represented with reviewable evidence artifacts.",
        "models": ("WebformRecipe", "WebformAttempt", "ContactEvidence"),
        "routes": (
            "/api/admin/webform-recipes",
            "/api/conversations/{conversation_id}/webform/prepare",
            "/api/conversations/{conversation_id}/webform/submit",
            "/api/webform-attempts/{attempt_id}",
        ),
        "source_files": ("services/messaging/webforms.py", "services/api/main.py"),
    },
    "sms_bridge": {
        "summary": "Masked-number allocation, inbound/status webhooks, opt-out state, and email handoff remain present.",
        "models": ("MaskedNumberBinding", "SmsBridgeState"),
        "routes": (
            "/twilio/sms/inbound",
            "/twilio/sms/status",
            "/twilio/sms/fallback",
            "/api/conversations/{conversation_id}/masked-number/allocate",
            "/api/conversations/{conversation_id}/masked-number/release",
            "/api/conversations/{conversation_id}/sms-bridge",
        ),
        "source_files": (
            "services/messaging/sms_bridge.py",
            "apps/web/src/lib/sms-consent.ts",
        ),
    },
    "voice": {
        "summary": "Voice contact-acquisition, Twilio callbacks, ConversationRelay, and transcript/result persistence remain present.",
        "models": ("VoiceCallAttempt",),
        "routes": (
            "/api/admin/voice/calls",
            "/api/admin/voice/calls/{call_id}",
            "/api/admin/voice/calls/{call_id}/cancel",
            "/twilio/voice/inbound",
            "/twilio/voice/outbound/twiml",
            "/twilio/voice/status",
            "/voice/ai",
            "/ws/twilio/conversation-relay",
        ),
        "source_files": (
            "services/messaging/twilio_gateway.py",
            "services/messaging/voice_agent.py",
            "services/orchestrator/voice_escalation.py",
        ),
    },
    "live_chat_and_contact_discovery": {
        "summary": "Bounded live-chat/contact-discovery intake, transcript capture, trusted email extraction, and kill-switch controls remain present.",
        "models": ("ContactDiscoveryAttempt", "WebchatTranscript", "ContactEvidence"),
        "routes": (
            "/api/admin/contact-discovery/metrics",
            "/api/contact-discovery/dealers/{dealer_id}/run",
            "/api/contact-discovery/{attempt_id}",
            "/api/contact-discovery/{attempt_id}/artifacts",
            "/api/contact-discovery/{attempt_id}/transcript",
            "/api/contact-discovery/{attempt_id}/bootstrap-email",
            "/api/contact-discovery/{attempt_id}/retry",
        ),
        "source_files": (
            "services/messaging/webchat_discovery/controls.py",
            "services/messaging/webchat_discovery/runner.py",
            "services/api/main.py",
        ),
    },
    "automation_health_and_recovery": {
        "summary": "Observational channel health and idempotent recovery planning remain available without bypassing policy.",
        "models": ("AutomationRecoveryAction", "Conversation", "Message"),
        "routes": (
            "/api/vehicle-requests/{request_id}/automation-health",
            "/api/admin/automation-health",
            "/api/admin/automation-health/recovery-plan",
            "/api/admin/automation-health/recovery-actions",
        ),
        "source_files": ("services/automation/health.py", "services/automation/recovery.py"),
    },
    "autopilot_no_outbound_baseline": {
        "summary": "Autopilot keeps no-op execution, provider governance, and pre-live review routes while live providers stay blocked.",
        "models": ("Conversation", "Message", "WebformAttempt", "SmsBridgeState", "VoiceCallAttempt"),
        "routes": (
            "/api/admin/autopilot-execution-providers",
            "/api/admin/autopilot-execution-providers/validate",
            "/api/admin/autopilot-pre-live-runbook",
            "/api/admin/autopilot-outreach-runs/{run_id}/noop-execution",
            "/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
        ),
        "source_files": (
            "services/orchestrator/execution_provider.py",
            "services/evaluation/autopilot_api_noop_simulation.py",
            "services/evaluation/autopilot_noop_simulation.py",
        ),
    },
}

EXPECTED_SOURCE_SYMBOLS: dict[str, tuple[str, ...]] = {
    "packages/db/models.py": (
        "class Dealer(Base):",
        "class DealerContactPoint(Base):",
        "class ContactEvidence(Base):",
        "class AutomationRecoveryAction(Base):",
        "class OutreachHook(Base):",
        "class SourcingJob(Base):",
    ),
    "services/orchestrator/sourcing.py": (
        "def decide_dealer_outreach",
        "async def source_dealers_for_request",
    ),
    "services/messaging/inventory_hooks.py": (
        "def generate_inventory_outreach_hook",
    ),
    "services/messaging/adapter.py": (
        "class SendGridProvider",
        "class PrivateEmailProvider",
        "class MessagingAdapter",
        "async def send_simple_email",
        "def verify_event_signature",
        "def verify_parse_signature",
    ),
    "services/messaging/webforms.py": (
        "def build_webform_submission_payload",
        "async def execute_webform_recipe",
    ),
    "services/messaging/sms_bridge.py": (
        "def masked_number_pool",
        "def sms_bridge_outbound_available",
        "async def allocate_masked_number_binding",
        "async def release_masked_number_binding",
        "async def bootstrap_email_handoff_from_bridge",
    ),
    "services/messaging/twilio_gateway.py": (
        "def twilio_voice_enabled",
        "def twilio_voice_outbound_configured",
        "def conversation_relay_enabled",
        "def send_outbound_voice_call",
    ),
    "services/messaging/voice_agent.py": (
        "def extract_voice_structured_result",
    ),
    "services/orchestrator/voice_escalation.py": (
        "async def run_voice_contact_escalation_iteration",
    ),
    "services/messaging/webchat_discovery/controls.py": (
        "def contact_discovery_kill_switch_enabled",
        "def contact_discovery_chat_first_enabled",
        "def contact_discovery_chat_fallback_enabled",
        "def contact_discovery_rep_chat_enabled",
    ),
    "services/messaging/webchat_discovery/runner.py": (
        "async def run_contact_discovery_browser",
    ),
    "services/automation/health.py": (
        "async def build_automation_health",
    ),
    "services/automation/recovery.py": (
        "def build_recovery_plan",
        "async def create_or_get_recovery_action",
    ),
    "services/api/main.py": (
        "def automation_runtime_config",
        "async def bootstrap_conversation_with_inventory_hook",
        "async def execute_contact_discovery_run",
        "async def run_contact_discovery_queue_iteration",
    ),
    "services/orchestrator/execution_provider.py": (
        "FORBIDDEN_OUTBOUND_SIDE_EFFECTS",
        "class BlockedExecutionProvider",
        "REGISTERED_EXECUTION_PROVIDERS",
    ),
}


@dataclass
class ChannelRuntimeCheck:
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
class ChannelRuntimeReport:
    passed: bool
    check_count: int
    checks: list[ChannelRuntimeCheck]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_count": self.check_count,
            "checks": [check.to_payload() for check in self.checks],
        }


def evaluate_channel_runtime_preservation(repo_root: Path | None = None) -> ChannelRuntimeReport:
    root = repo_root or REPO_ROOT
    checks = [
        _run_check("preserved_surface_manifest", _check_preserved_surface_manifest, root),
        _run_check("runtime_models", _check_runtime_models, root),
        _run_check("implementation_symbols", _check_implementation_symbols, root),
        _run_check("api_route_surface", _check_api_route_surface, root),
        _run_check("configuration_surface", _check_configuration_surface, root),
        _run_check("execution_provider_boundary", _check_execution_provider_boundary, root),
        _run_check("preservation_documentation", _check_preservation_documentation, root),
    ]
    return ChannelRuntimeReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _run_check(
    name: str,
    check_fn: Callable[[Path], ChannelRuntimeCheck],
    repo_root: Path,
) -> ChannelRuntimeCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - report boundary
        return ChannelRuntimeCheck(
            name=name,
            passed=False,
            summary=f"{name} raised {exc.__class__.__name__}",
            failures=[str(exc)],
        )


def _check_runtime_models(repo_root: Path) -> ChannelRuntimeCheck:
    del repo_root
    failures: list[str] = []
    observed: dict[str, list[str]] = {}
    for model, required_columns in EXPECTED_MODEL_COLUMNS.items():
        columns = {column.name for column in model.__table__.columns}
        observed[model.__name__] = sorted(columns)
        missing = sorted(required_columns - columns)
        for column_name in missing:
            failures.append(f"{model.__name__} missing required column: {column_name}")

    return ChannelRuntimeCheck(
        name="runtime_models",
        passed=not failures,
        summary="Channel persistence models still expose the columns needed by live email, webform, SMS, voice, chat, and audit flows.",
        failures=failures,
        details={"models": observed},
    )


def _check_preserved_surface_manifest(repo_root: Path) -> ChannelRuntimeCheck:
    failures: list[str] = []
    actual_routes = _collect_routes()
    expected_model_names = {model.__name__ for model in EXPECTED_MODEL_COLUMNS}
    surface_details: dict[str, dict[str, Any]] = {}

    for surface_name, surface in sorted(PRESERVED_CHANNEL_SURFACES.items()):
        summary = str(surface.get("summary", ""))
        models = tuple(surface.get("models", ()))
        routes = tuple(surface.get("routes", ()))
        source_files = tuple(surface.get("source_files", ()))

        _expect(bool(summary), failures, f"{surface_name} missing surface summary")
        _expect(bool(models), failures, f"{surface_name} missing model list")
        _expect(bool(routes), failures, f"{surface_name} missing route list")
        _expect(bool(source_files), failures, f"{surface_name} missing source file list")

        missing_models = sorted(model_name for model_name in models if model_name not in expected_model_names)
        for model_name in missing_models:
            failures.append(f"{surface_name} references unknown model: {model_name}")

        missing_routes = sorted(route for route in routes if route not in actual_routes)
        for route in missing_routes:
            failures.append(f"{surface_name} references missing route: {route}")

        missing_files = sorted(relative_path for relative_path in source_files if not (repo_root / relative_path).exists())
        for relative_path in missing_files:
            failures.append(f"{surface_name} references missing source file: {relative_path}")

        surface_details[surface_name] = {
            "summary": summary,
            "models": list(models),
            "routes": list(routes),
            "source_files": list(source_files),
        }

    return ChannelRuntimeCheck(
        name="preserved_surface_manifest",
        passed=not failures,
        summary="The smoke manifest ties every preserved channel family to concrete models, routes, and source files.",
        failures=failures,
        details={"surfaces": surface_details},
    )


def _check_implementation_symbols(repo_root: Path) -> ChannelRuntimeCheck:
    failures: list[str] = []
    observed: dict[str, list[str]] = {}
    for relative_path, required_symbols in sorted(EXPECTED_SOURCE_SYMBOLS.items()):
        source = _read_text(repo_root / relative_path, failures)
        present: list[str] = []
        for symbol in required_symbols:
            if symbol in source:
                present.append(symbol)
            else:
                failures.append(f"{relative_path} missing implementation symbol: {symbol}")
        observed[relative_path] = present

    return ChannelRuntimeCheck(
        name="implementation_symbols",
        passed=not failures,
        summary="Core channel implementation symbols still exist behind the preserved models and routes.",
        failures=failures,
        details={"files_checked": sorted(EXPECTED_SOURCE_SYMBOLS), "observed_symbols": observed},
    )


def _check_api_route_surface(repo_root: Path) -> ChannelRuntimeCheck:
    del repo_root
    failures: list[str] = []
    actual_routes = _collect_routes()
    for path, expected_methods in EXPECTED_ROUTES.items():
        actual_methods = actual_routes.get(path)
        if actual_methods is None:
            failures.append(f"missing route: {path}")
            continue
        missing_methods = sorted(expected_methods - actual_methods)
        for method in missing_methods:
            failures.append(f"{path} missing method: {method}")

    return ChannelRuntimeCheck(
        name="api_route_surface",
        passed=not failures,
        summary="Channel API, webhook, automation-health, and provider-governance routes are still registered.",
        failures=failures,
        details={"route_count": len(actual_routes), "expected_route_count": len(EXPECTED_ROUTES)},
    )


def _check_configuration_surface(repo_root: Path) -> ChannelRuntimeCheck:
    failures: list[str] = []
    env_example = _read_text(repo_root / ".env.example", failures)
    render_yaml = _read_text(repo_root / "render.yaml", failures)

    for key in sorted(REQUIRED_ENV_KEYS):
        _expect(f"{key}=" in env_example, failures, f".env.example missing channel env key: {key}")
        _expect(f"- key: {key}" in render_yaml, failures, f"render.yaml missing channel env key: {key}")

    render_values: dict[str, list[str]] = {}
    for key, expected_values in sorted(REQUIRED_RENDER_ENV_VALUES.items()):
        values = _render_env_values(render_yaml, key)
        render_values[key] = values
        _expect(values, failures, f"render.yaml has no value entries for {key}")
        unexpected = [value for value in values if value not in expected_values]
        for value in unexpected:
            failures.append(f"render.yaml {key} drifted to {value!r}; expected one of {sorted(expected_values)}")

    return ChannelRuntimeCheck(
        name="configuration_surface",
        passed=not failures,
        summary="Render and example env files still expose the current channel runtime controls and expected defaults.",
        failures=failures,
        details={"render_values": render_values},
    )


def _check_execution_provider_boundary(repo_root: Path) -> ChannelRuntimeCheck:
    del repo_root
    failures: list[str] = []
    registry_validation = validate_execution_provider_registry()
    _expect(registry_validation.get("passed") is True, failures, "registered execution provider registry is not valid")
    _expect(
        registry_validation.get("approved_registered_provider_names") == [EXECUTION_PROVIDER_NOOP],
        failures,
        "only noop should be an approved registered execution provider",
    )

    manifest_entries = {entry["name"]: entry for entry in list_execution_provider_manifest_entries()}
    _expect(LIVE_PROVIDER_NAMES.issubset(manifest_entries), failures, "live provider manifest entries missing")
    _expect(LIVE_PROVIDER_NAMES.issubset(EXECUTION_PROVIDER_APPROVAL_MANIFEST), failures, "live provider manifest constants missing")

    blocked_results: dict[str, dict[str, Any]] = {}
    for provider_name in sorted(LIVE_PROVIDER_NAMES):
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
            for flag in (
                "live_outbound_enabled",
                "external_provider_enabled",
                "creates_outbound_records",
            ):
                _expect(
                    entry.get(flag) is True,
                    failures,
                    f"{provider_name} manifest {flag} drifted",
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

        result = execute_execution_provider(
            ExecutionProviderRequest(
                provider_name=provider_name,
                target_envelope_id=1,
                channel="email_draft_review",
                template_id="otdzen.channel_runtime_preservation_smoke",
                template_version="v1",
                draft_fingerprint="channel-runtime-preservation-smoke",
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
        _expect(result.get("allowed") is False, failures, f"{provider_name} must not be allowed")
        _expect(result.get("external_provider_called") is False, failures, f"{provider_name} must not call a provider")
        _expect(result.get("outbound_record_created") is False, failures, f"{provider_name} must not create outbound records")

    return ChannelRuntimeCheck(
        name="execution_provider_boundary",
        passed=not failures,
        summary="Wave 2 adapters are code-eligible, SMS/voice remain blocked, and the legacy validation endpoint cannot send.",
        failures=failures,
        details={"registry": registry_validation, "blocked_results": blocked_results},
    )


def _check_preservation_documentation(repo_root: Path) -> ChannelRuntimeCheck:
    failures: list[str] = []
    doc = _read_text(repo_root / "docs" / "channel-runtime-preservation-map.md", failures)
    for required in (
        "# Existing Channel Runtime Preservation Map + Smoke v1",
        "Dealer outreach and inventory sourcing",
        "Production email",
        "Dealer webforms",
        "SMS bridge",
        "Voice",
        "Live chat and contact discovery",
        "Automation health and recovery",
        "Autopilot no-outbound baseline",
        "Smoke v1 Checklist",
        "Do not use smoke verification to perform live dealer sends",
    ):
        _expect(required in doc, failures, f"channel runtime preservation doc missing: {required}")

    readme = _read_text(repo_root / "README.md", failures)
    _expect("docs/channel-runtime-preservation-map.md" in readme, failures, "README must link the channel runtime preservation map")

    return ChannelRuntimeCheck(
        name="preservation_documentation",
        passed=not failures,
        summary="Channel preservation docs still name the runtime surfaces and smoke boundary.",
        failures=failures,
    )


def _collect_routes() -> dict[str, set[str]]:
    routes: dict[str, set[str]] = {}
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path:
            continue
        methods = set(getattr(route, "methods", None) or ())
        if not methods and route.__class__.__name__ == "APIWebSocketRoute":
            methods = {"WEBSOCKET"}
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


def _expect(condition: bool, failures: list[str], message: str) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run OTDZEN channel runtime preservation smoke.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_channel_runtime_preservation(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
