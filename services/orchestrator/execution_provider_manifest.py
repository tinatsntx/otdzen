from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping


EXECUTION_PROVIDER_MANIFEST_VERSION = "autopilot-execution-provider-manifest-v1"
EXECUTION_PROVIDER_APPROVAL_APPROVED = "approved"
EXECUTION_PROVIDER_APPROVAL_BLOCKED = "blocked_pending_review"


@dataclass(frozen=True)
class ExecutionProviderManifestEntry:
    name: str
    approval_status: str
    adapter_kind: str
    approved_channels: tuple[str, ...] = ()
    contract_version: str = "autopilot-execution-provider-contract-v1"
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    review_required: bool = True
    review_ticket: str | None = None
    reason: str = ""

    @property
    def registration_approved(self) -> bool:
        return self.approval_status == EXECUTION_PROVIDER_APPROVAL_APPROVED

    def to_payload(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["approved_channels"] = list(self.approved_channels)
        payload["registration_approved"] = self.registration_approved
        payload["manifest_version"] = EXECUTION_PROVIDER_MANIFEST_VERSION
        return payload


@dataclass(frozen=True)
class ExecutionProviderManifestValidation:
    passed: bool
    manifest_version: str
    registered_provider_names: tuple[str, ...]
    approved_registered_provider_names: tuple[str, ...]
    blocked_registered_provider_names: tuple[str, ...]
    failures: tuple[str, ...]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "manifest_version": self.manifest_version,
            "registered_provider_names": list(self.registered_provider_names),
            "approved_registered_provider_names": list(self.approved_registered_provider_names),
            "blocked_registered_provider_names": list(self.blocked_registered_provider_names),
            "failures": list(self.failures),
        }


EXECUTION_PROVIDER_APPROVAL_MANIFEST: dict[str, ExecutionProviderManifestEntry] = {
    "noop": ExecutionProviderManifestEntry(
        name="noop",
        approval_status=EXECUTION_PROVIDER_APPROVAL_APPROVED,
        adapter_kind="noop_rehearsal",
        approved_channels=("email_draft_review",),
        review_required=False,
        reason="Deterministic no-op rehearsal provider; never calls external providers or creates outbound records.",
    ),
    "sendgrid": ExecutionProviderManifestEntry(
        name="sendgrid",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        adapter_kind="live_email_provider",
        approved_channels=(),
        reason="Live email delivery requires separate policy, buyer-approval, compliance, and deployment review.",
    ),
    "private_email": ExecutionProviderManifestEntry(
        name="private_email",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        adapter_kind="live_email_provider",
        approved_channels=(),
        reason="SMTP/IMAP delivery remains outside Autopilot execution until explicitly reviewed.",
    ),
    "webform": ExecutionProviderManifestEntry(
        name="webform",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        adapter_kind="live_webform_provider",
        approved_channels=(),
        reason="Dealer webform submission requires separate anti-spam, policy, and audit review.",
    ),
    "twilio_sms": ExecutionProviderManifestEntry(
        name="twilio_sms",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        adapter_kind="live_sms_provider",
        approved_channels=(),
        reason="Cold outbound SMS is not approved for Autopilot execution.",
    ),
    "voice": ExecutionProviderManifestEntry(
        name="voice",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        adapter_kind="live_voice_provider",
        approved_channels=(),
        reason="Autonomous voice outreach is outside launch scope.",
    ),
}


def normalize_manifest_provider_name(provider_name: str | None) -> str:
    return (provider_name or "").strip().lower().replace("-", "_").replace(" ", "_")


def get_execution_provider_manifest_entry(provider_name: str | None) -> ExecutionProviderManifestEntry | None:
    return EXECUTION_PROVIDER_APPROVAL_MANIFEST.get(normalize_manifest_provider_name(provider_name))


def list_execution_provider_manifest_entries() -> list[dict[str, Any]]:
    return [
        entry.to_payload()
        for entry in sorted(EXECUTION_PROVIDER_APPROVAL_MANIFEST.values(), key=lambda item: item.name)
    ]


def execution_provider_registration_failures(provider_name: str, capabilities: Any) -> tuple[str, ...]:
    normalized = normalize_manifest_provider_name(provider_name)
    entry = get_execution_provider_manifest_entry(normalized)
    failures: list[str] = []
    if entry is None:
        return (f"Execution provider '{normalized}' is not listed in the approval manifest.",)
    if not entry.registration_approved:
        failures.append(
            f"Execution provider '{normalized}' is {entry.approval_status}; it cannot be registered for execution."
        )

    capability_name = normalize_manifest_provider_name(getattr(capabilities, "name", None))
    if capability_name != normalized:
        failures.append(f"Execution provider '{normalized}' capabilities are named '{capability_name}'.")
    if getattr(capabilities, "adapter_kind", None) != entry.adapter_kind:
        failures.append(f"Execution provider '{normalized}' adapter kind does not match the approval manifest.")
    if getattr(capabilities, "contract_version", None) != entry.contract_version:
        failures.append(f"Execution provider '{normalized}' contract version does not match the approval manifest.")

    supported_channels = tuple(str(channel) for channel in getattr(capabilities, "supported_channels", ()) or ())
    unapproved_channels = sorted(set(supported_channels) - set(entry.approved_channels))
    if unapproved_channels:
        failures.append(
            f"Execution provider '{normalized}' exposes unapproved channels: {', '.join(unapproved_channels)}."
        )
    if bool(getattr(capabilities, "live_outbound_enabled", False)) != entry.live_outbound_enabled:
        failures.append(f"Execution provider '{normalized}' live outbound flag does not match the manifest.")
    if bool(getattr(capabilities, "external_provider_enabled", False)) != entry.external_provider_enabled:
        failures.append(f"Execution provider '{normalized}' external provider flag does not match the manifest.")
    if bool(getattr(capabilities, "creates_outbound_records", False)) != entry.creates_outbound_records:
        failures.append(f"Execution provider '{normalized}' outbound-record flag does not match the manifest.")
    return tuple(failures)


def is_execution_provider_registration_approved(provider_name: str, capabilities: Any) -> bool:
    return not execution_provider_registration_failures(provider_name, capabilities)


def validate_registered_execution_providers(
    registry: Mapping[str, Any],
) -> ExecutionProviderManifestValidation:
    failures: list[str] = []
    approved: list[str] = []
    blocked: list[str] = []
    registered_names = tuple(sorted(normalize_manifest_provider_name(name) for name in registry))

    for provider_name, provider in sorted(registry.items(), key=lambda item: normalize_manifest_provider_name(item[0])):
        normalized = normalize_manifest_provider_name(provider_name)
        provider_failures = execution_provider_registration_failures(
            normalized,
            getattr(provider, "capabilities", None),
        )
        if provider_failures:
            blocked.append(normalized)
            failures.extend(provider_failures)
        else:
            approved.append(normalized)

    return ExecutionProviderManifestValidation(
        passed=not failures,
        manifest_version=EXECUTION_PROVIDER_MANIFEST_VERSION,
        registered_provider_names=registered_names,
        approved_registered_provider_names=tuple(approved),
        blocked_registered_provider_names=tuple(blocked),
        failures=tuple(failures),
    )
