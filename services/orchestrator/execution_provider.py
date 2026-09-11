from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    EXECUTION_PROVIDER_APPROVAL_MANIFEST,
    is_execution_provider_registration_approved,
    validate_registered_execution_providers,
)


EXECUTION_PROVIDER_CONTRACT_VERSION = "autopilot-execution-provider-contract-v1"
EXECUTION_PROVIDER_NOOP = "noop"
EXECUTION_PROVIDER_BLOCKED = "blocked"
EXECUTION_PROVIDER_STATUS_READY = "simulated_ready"
EXECUTION_PROVIDER_STATUS_BLOCKED = "blocked"
EXECUTION_PROVIDER_STATUS_MISSING_CONTEXT = "missing_context"

EXECUTION_PROVIDER_REQUIRED_INPUTS: tuple[str, ...] = (
    "target_envelope_id",
    "channel",
    "template_id",
    "template_version",
    "draft_fingerprint",
    "policy_decision",
    "launch_eligibility_status",
)

FORBIDDEN_OUTBOUND_SIDE_EFFECTS: tuple[str, ...] = (
    "Conversation",
    "Message",
    "WebformAttempt",
    "SmsBridgeState",
    "MaskedNumberBinding",
    "VoiceCallAttempt",
    "ContactDiscoveryAttempt",
    "WebchatTranscript",
    "EmailDeliveryEvent",
    "billing_provider_call",
    "checkout_session",
    "payment_authorization",
)


@dataclass(frozen=True)
class ExecutionProviderCapabilities:
    name: str
    adapter_kind: str
    registered: bool
    enabled: bool
    supported_channels: tuple[str, ...]
    required_inputs: tuple[str, ...] = EXECUTION_PROVIDER_REQUIRED_INPUTS
    forbidden_side_effects: tuple[str, ...] = FORBIDDEN_OUTBOUND_SIDE_EFFECTS
    contract_version: str = EXECUTION_PROVIDER_CONTRACT_VERSION
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    disclosure: str = (
        "Execution providers must run after buyer approval, policy validation, launch "
        "eligibility, and zero-side-effect preflight. The approval manifest is the "
        "single registration source; live providers execute through the DB-backed "
        "dispatch transport, while this registry keeps deterministic no-op rehearsal."
    )

    def to_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "contract_version": self.contract_version,
            "adapter_kind": self.adapter_kind,
            "registered": self.registered,
            "enabled": self.enabled,
            "supported_channels": list(self.supported_channels),
            "required_inputs": list(self.required_inputs),
            "forbidden_side_effects": list(self.forbidden_side_effects),
            "live_outbound_enabled": self.live_outbound_enabled,
            "external_provider_enabled": self.external_provider_enabled,
            "creates_outbound_records": self.creates_outbound_records,
            "disclosure": self.disclosure,
        }


@dataclass(frozen=True)
class ExecutionProviderRequest:
    provider_name: str = EXECUTION_PROVIDER_NOOP
    target_envelope_id: int | None = None
    channel: str | None = None
    template_id: str | None = None
    template_version: str | None = None
    draft_fingerprint: str | None = None
    policy_decision: Mapping[str, Any] | None = None
    launch_eligibility_status: str | None = None
    dealer_id: int | None = None
    dealer_name: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def missing_required_inputs(self) -> tuple[str, ...]:
        missing: list[str] = []
        for key in EXECUTION_PROVIDER_REQUIRED_INPUTS:
            value = getattr(self, key)
            if value is None or value == "" or value == {}:
                missing.append(key)
        return tuple(missing)


@dataclass(frozen=True)
class ExecutionProviderResult:
    provider_name: str
    adapter: str
    status: str
    allowed: bool
    reason: str
    capabilities: ExecutionProviderCapabilities
    required_inputs_missing: tuple[str, ...] = ()
    would_prepare_channel: str | None = None
    would_reference_template_id: str | None = None
    would_reference_fingerprint: str | None = None
    external_provider_called: bool = False
    outbound_record_created: bool = False
    forbidden_side_effects_confirmed: bool = True
    audit_payload: Mapping[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        capabilities = self.capabilities.to_payload()
        return {
            "provider_name": self.provider_name,
            "provider_contract_version": self.capabilities.contract_version,
            "adapter": self.adapter,
            "status": self.status,
            "allowed": self.allowed,
            "reason": self.reason,
            "capabilities": capabilities,
            "provider_registered": capabilities["registered"],
            "provider_enabled": capabilities["enabled"],
            "live_outbound_enabled": capabilities["live_outbound_enabled"],
            "external_provider_enabled": capabilities["external_provider_enabled"],
            "creates_outbound_records": capabilities["creates_outbound_records"],
            "supported_channels": capabilities["supported_channels"],
            "required_inputs": capabilities["required_inputs"],
            "required_inputs_missing": list(self.required_inputs_missing),
            "forbidden_side_effects": capabilities["forbidden_side_effects"],
            "would_prepare_channel": self.would_prepare_channel,
            "would_reference_template_id": self.would_reference_template_id,
            "would_reference_fingerprint": self.would_reference_fingerprint,
            "external_provider_called": self.external_provider_called,
            "outbound_record_created": self.outbound_record_created,
            "forbidden_side_effects_confirmed": self.forbidden_side_effects_confirmed,
            "audit_payload": dict(self.audit_payload),
        }


class ExecutionProvider(Protocol):
    capabilities: ExecutionProviderCapabilities

    def execute(self, request: ExecutionProviderRequest) -> ExecutionProviderResult:
        ...


class NoopExecutionProvider:
    capabilities = ExecutionProviderCapabilities(
        name=EXECUTION_PROVIDER_NOOP,
        adapter_kind="noop_rehearsal",
        registered=True,
        enabled=True,
        supported_channels=("email_draft_review",),
    )

    def execute(self, request: ExecutionProviderRequest) -> ExecutionProviderResult:
        missing = request.missing_required_inputs()
        status = EXECUTION_PROVIDER_STATUS_MISSING_CONTEXT if missing else EXECUTION_PROVIDER_STATUS_READY
        allowed = not missing
        reason = (
            "No-op provider verified required context and simulated a draft-review handoff without side effects."
            if allowed
            else "No-op provider is missing required context for deterministic rehearsal."
        )
        return ExecutionProviderResult(
            provider_name=self.capabilities.name,
            adapter=EXECUTION_PROVIDER_NOOP,
            status=status,
            allowed=allowed,
            reason=reason,
            capabilities=self.capabilities,
            required_inputs_missing=missing,
            would_prepare_channel=request.channel or "email_draft_review",
            would_reference_template_id=request.template_id,
            would_reference_fingerprint=request.draft_fingerprint,
            audit_payload={
                "provider_contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
                "target_envelope_id": request.target_envelope_id,
                "dealer_id": request.dealer_id,
                "dealer_name": request.dealer_name,
                "template_id": request.template_id,
                "template_version": request.template_version,
                "launch_eligibility_status": request.launch_eligibility_status,
                "policy_allowed": bool(dict(request.policy_decision or {}).get("allowed")),
                "external_provider_called": False,
                "outbound_record_created": False,
            },
        )


class ManifestBackedExecutionProvider:
    """Registry entry for a manifest-approved live provider.

    Live sends do not run through this rehearsal registry — they are executed
    by the DB-backed dispatch executor/transport in
    ``live_execution_providers``. This entry exists so the manifest is the
    single approval source and ``get_execution_provider`` resolves approved
    providers instead of collapsing them into ``blocked``.
    """

    def __init__(self, entry: Any) -> None:
        self.capabilities = ExecutionProviderCapabilities(
            name=entry.name,
            adapter_kind=entry.adapter_kind,
            registered=True,
            enabled=entry.live_outbound_enabled,
            supported_channels=tuple(entry.approved_channels),
            live_outbound_enabled=entry.live_outbound_enabled,
            external_provider_enabled=entry.external_provider_enabled,
            creates_outbound_records=entry.creates_outbound_records,
            disclosure=entry.reason,
        )

    def execute(self, request: ExecutionProviderRequest) -> ExecutionProviderResult:
        missing = request.missing_required_inputs()
        return ExecutionProviderResult(
            provider_name=self.capabilities.name,
            adapter=self.capabilities.adapter_kind,
            status=EXECUTION_PROVIDER_STATUS_BLOCKED,
            allowed=False,
            reason=(
                f"Execution provider '{self.capabilities.name}' is manifest-approved for live "
                "dispatch and does not run through the no-op rehearsal path; use the DB-backed "
                "dispatch executor."
            ),
            capabilities=self.capabilities,
            required_inputs_missing=missing,
            audit_payload={
                "provider_contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
                "requested_provider": request.provider_name or self.capabilities.name,
                "live_transport_path_required": True,
                "external_provider_called": False,
                "outbound_record_created": False,
            },
        )


class BlockedExecutionProvider:
    def __init__(self, provider_name: str) -> None:
        self.capabilities = ExecutionProviderCapabilities(
            name=provider_name or EXECUTION_PROVIDER_BLOCKED,
            adapter_kind=EXECUTION_PROVIDER_BLOCKED,
            registered=False,
            enabled=False,
            supported_channels=(),
            disclosure="Unknown or unapproved execution providers are blocked until explicitly implemented and reviewed.",
        )

    def execute(self, request: ExecutionProviderRequest) -> ExecutionProviderResult:
        provider_name = request.provider_name or self.capabilities.name
        return ExecutionProviderResult(
            provider_name=provider_name,
            adapter=EXECUTION_PROVIDER_BLOCKED,
            status=EXECUTION_PROVIDER_STATUS_BLOCKED,
            allowed=False,
            reason=f"Execution provider '{provider_name}' is not registered or approved in the manifest.",
            capabilities=self.capabilities,
            required_inputs_missing=request.missing_required_inputs(),
            audit_payload={
                "provider_contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
                "requested_provider": provider_name,
                "blocked_unknown_or_live_provider": True,
                "external_provider_called": False,
                "outbound_record_created": False,
            },
        )


def _build_registered_providers() -> dict[str, ExecutionProvider]:
    providers: dict[str, ExecutionProvider] = {
        EXECUTION_PROVIDER_NOOP: NoopExecutionProvider(),
    }
    for name, entry in EXECUTION_PROVIDER_APPROVAL_MANIFEST.items():
        if name == EXECUTION_PROVIDER_NOOP or entry.approval_status != EXECUTION_PROVIDER_APPROVAL_APPROVED:
            continue
        providers[name] = ManifestBackedExecutionProvider(entry)
    return providers


REGISTERED_EXECUTION_PROVIDERS: dict[str, ExecutionProvider] = _build_registered_providers()


def normalize_execution_provider_name(provider_name: str | None) -> str:
    return (provider_name or "").strip().lower() or EXECUTION_PROVIDER_BLOCKED


def get_execution_provider(provider_name: str | None) -> ExecutionProvider:
    normalized = normalize_execution_provider_name(provider_name)
    provider = REGISTERED_EXECUTION_PROVIDERS.get(normalized)
    if provider is not None and is_execution_provider_registration_approved(normalized, provider.capabilities):
        return provider
    return BlockedExecutionProvider(normalized)


def list_execution_provider_capabilities() -> list[dict[str, Any]]:
    return [
        provider.capabilities.to_payload()
        for provider in sorted(REGISTERED_EXECUTION_PROVIDERS.values(), key=lambda item: item.capabilities.name)
        if is_execution_provider_registration_approved(provider.capabilities.name, provider.capabilities)
    ]


def validate_execution_provider_registry() -> dict[str, Any]:
    return validate_registered_execution_providers(REGISTERED_EXECUTION_PROVIDERS).to_payload()


def execute_execution_provider(request: ExecutionProviderRequest) -> ExecutionProviderResult:
    return get_execution_provider(request.provider_name).execute(request)
