from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping


EXECUTION_PROVIDER_MANIFEST_VERSION = "autopilot-execution-provider-manifest-v1"
EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION = "autopilot-execution-provider-approval-packet-v1"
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


@dataclass(frozen=True)
class ExecutionProviderApprovalChecklistItem:
    key: str
    label: str
    status: str
    required: bool
    summary: str

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutionProviderApprovalPacket:
    provider_name: str
    provider_label: str
    channel_family: str
    adapter_kind: str
    approval_status: str
    reason: str
    required_evidence: tuple[ExecutionProviderApprovalChecklistItem, ...]
    approval_blockers: tuple[str, ...]
    operator_review_notes: tuple[str, ...]
    requested_channels: tuple[str, ...] = ()
    next_review_step: str = "Complete the evidence checklist and request an explicit product, policy, compliance, and deployment review."
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False

    @property
    def registration_approved(self) -> bool:
        return self.approval_status == EXECUTION_PROVIDER_APPROVAL_APPROVED

    def to_payload(self) -> dict[str, Any]:
        manifest_entry = get_execution_provider_manifest_entry(self.provider_name)
        return {
            "packet_version": EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
            "manifest_version": EXECUTION_PROVIDER_MANIFEST_VERSION,
            "provider_name": self.provider_name,
            "provider_label": self.provider_label,
            "channel_family": self.channel_family,
            "adapter_kind": self.adapter_kind,
            "approval_status": self.approval_status,
            "registration_approved": self.registration_approved,
            "reason": self.reason,
            "requested_channels": list(self.requested_channels),
            "required_evidence": [item.to_payload() for item in self.required_evidence],
            "approval_blockers": list(self.approval_blockers),
            "operator_review_notes": list(self.operator_review_notes),
            "next_review_step": self.next_review_step,
            "read_only": self.read_only,
            "non_executing": self.non_executing,
            "live_outbound_enabled": self.live_outbound_enabled,
            "external_provider_enabled": self.external_provider_enabled,
            "creates_outbound_records": self.creates_outbound_records,
            "manifest_entry": manifest_entry.to_payload() if manifest_entry else {},
        }


def _required_evidence(*items: tuple[str, str, str]) -> tuple[ExecutionProviderApprovalChecklistItem, ...]:
    return tuple(
        ExecutionProviderApprovalChecklistItem(
            key=key,
            label=label,
            status="required",
            required=True,
            summary=summary,
        )
        for key, label, summary in items
    )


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


_COMMON_LIVE_PROVIDER_EVIDENCE: tuple[tuple[str, str, str], ...] = (
    (
        "buyer_scope_and_approval_gates",
        "Buyer scope and approvals",
        "Prove every outbound action is buyer-scoped and sensitive actions remain behind ApprovalGate records.",
    ),
    (
        "policy_before_delivery",
        "Policy before delivery",
        "Show policy middleware runs after draft creation and before any live delivery, submission, text, call, or chat.",
    ),
    (
        "no_oidc_claim_state",
        "No OIDC claim state",
        "Confirm OIDC remains authentication-only and does not populate approval, policy, quote, request, or transaction state.",
    ),
    (
        "audit_and_product_events",
        "Audit evidence",
        "Define privacy-safe audit/product events without raw documents, secrets, tokens, or full message bodies.",
    ),
    (
        "rate_limits_and_rollback",
        "Rate limits and rollback",
        "Document provider throttles, idempotency, failure handling, kill switch, and rollback procedure.",
    ),
    (
        "no_forbidden_side_effects",
        "Forbidden side-effect proof",
        "Regression tests must prove no deposit, payment, credit, title, trade, contract, CRM, voice, or unsupported delivery action occurs.",
    ),
)


EXECUTION_PROVIDER_APPROVAL_PACKETS: dict[str, ExecutionProviderApprovalPacket] = {
    "sendgrid": ExecutionProviderApprovalPacket(
        provider_name="sendgrid",
        provider_label="SendGrid live email",
        channel_family="email",
        adapter_kind="live_email_provider",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        requested_channels=("email",),
        reason="Live email delivery remains blocked until policy, compliance, deliverability, and deployment review are complete.",
        required_evidence=_required_evidence(
            *_COMMON_LIVE_PROVIDER_EVIDENCE,
            (
                "email_deliverability_and_suppression",
                "Email deliverability controls",
                "Provide suppression, bounce, unsubscribe, domain-authentication, and complaint-handling evidence.",
            ),
            (
                "draft_only_fallback",
                "Draft-only fallback",
                "Prove production can remain draft/stub-only if live provider configuration is absent or disabled.",
            ),
        ),
        approval_blockers=(
            "No production SendGrid delivery adapter is approved for Autopilot execution.",
            "No evidence packet has approved deliverability, suppression, rollback, and buyer-approval controls.",
            "No live email provider credentials should be required for the current no-op launch path.",
        ),
        operator_review_notes=(
            "Keep the existing stub/draft flow as the only safe email behavior until this packet is approved.",
            "Approval of this packet must not bypass buyer target-set or message-preview review gates.",
        ),
    ),
    "private_email": ExecutionProviderApprovalPacket(
        provider_name="private_email",
        provider_label="Private mailbox SMTP/IMAP",
        channel_family="email",
        adapter_kind="live_email_provider",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        requested_channels=("email",),
        reason="Private mailbox delivery is blocked until mailbox authorization, audit, compliance, and revocation controls are reviewed.",
        required_evidence=_required_evidence(
            *_COMMON_LIVE_PROVIDER_EVIDENCE,
            (
                "mailbox_authorization_and_revocation",
                "Mailbox authorization",
                "Document mailbox owner authorization, token storage, revocation, and least-privilege scopes.",
            ),
            (
                "inbound_thread_reconciliation",
                "Thread reconciliation",
                "Show safe inbound normalization, thread matching, bounce handling, and replay protection.",
            ),
        ),
        approval_blockers=(
            "No private mailbox send adapter is approved for Autopilot execution.",
            "Mailbox credential storage, revocation, and inbound thread reconciliation have not been approved.",
        ),
        operator_review_notes=(
            "Private mailbox approval must be separate from SendGrid approval because credential and inbox risks differ.",
            "The provider must remain hidden from the registered-provider list while blocked.",
        ),
    ),
    "webform": ExecutionProviderApprovalPacket(
        provider_name="webform",
        provider_label="Dealer webform submission",
        channel_family="webform",
        adapter_kind="live_webform_provider",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        requested_channels=("webform",),
        reason="Dealer webform submission remains blocked until anti-spam, consent, policy, evidence, and terms review are complete.",
        required_evidence=_required_evidence(
            *_COMMON_LIVE_PROVIDER_EVIDENCE,
            (
                "dealer_terms_and_robots_review",
                "Dealer terms review",
                "Show source-specific terms, robots, and submission-rule evidence before any webform automation.",
            ),
            (
                "submission_preview_and_receipt",
                "Submission preview and receipt",
                "Require a policy-checked preview, buyer review where needed, screenshot/DOM evidence, and receipt tracking.",
            ),
        ),
        approval_blockers=(
            "No dealer webform submitter is approved for Autopilot execution.",
            "Terms review, anti-spam controls, and receipt evidence are not approved.",
            "Contact discovery or live webform submission must not start from the operator console.",
        ),
        operator_review_notes=(
            "Webform provider approval must preserve dealer domain policy and rate limits.",
            "Do not expose public VDP ingestion or contact discovery by approving this packet alone.",
        ),
    ),
    "twilio_sms": ExecutionProviderApprovalPacket(
        provider_name="twilio_sms",
        provider_label="Twilio SMS outreach",
        channel_family="sms",
        adapter_kind="live_sms_provider",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        requested_channels=("sms",),
        reason="Outbound SMS remains blocked; launch scope is email-first and cannot advertise SMS opt-in without matching number-binding evidence.",
        required_evidence=_required_evidence(
            *_COMMON_LIVE_PROVIDER_EVIDENCE,
            (
                "sms_consent_and_number_binding",
                "SMS consent and number binding",
                "Prove opt-in, STOP/HELP handling, A2P compliance, and MaskedNumberBinding existence before any SMS path.",
            ),
            (
                "sms_content_and_frequency_review",
                "SMS content review",
                "Provide policy-tested templates, quiet-hour rules, frequency caps, and failure/bounce handling.",
            ),
        ),
        approval_blockers=(
            "Cold outbound SMS is outside the approved launch scope.",
            "No SMS opt-in, A2P registration, or MaskedNumberBinding review has approved this provider.",
        ),
        operator_review_notes=(
            "Dealer outreach must not advertise SMS opt-in unless a matching MaskedNumberBinding exists or is created by an approved flow.",
            "Approval of this packet must not create autonomous voice or live chat capability.",
        ),
    ),
    "voice": ExecutionProviderApprovalPacket(
        provider_name="voice",
        provider_label="Autonomous voice outreach",
        channel_family="voice",
        adapter_kind="live_voice_provider",
        approval_status=EXECUTION_PROVIDER_APPROVAL_BLOCKED,
        requested_channels=("voice",),
        reason="Autonomous voice outreach is outside launch scope and remains blocked.",
        required_evidence=_required_evidence(
            *_COMMON_LIVE_PROVIDER_EVIDENCE,
            (
                "voice_non_goal_review",
                "Voice non-goal review",
                "Record explicit product approval before any voice expansion because autonomous voice is a launch non-goal.",
            ),
            (
                "call_recording_and_disclosure",
                "Call recording and disclosure",
                "Document consent, disclosure, recording, retention, and jurisdiction controls before any future voice review.",
            ),
        ),
        approval_blockers=(
            "Autonomous voice is a stated non-goal for this launch.",
            "No call disclosure, consent, recording, or jurisdictional controls have approved live voice.",
        ),
        operator_review_notes=(
            "This packet is a governance artifact only and must not be used to build voice outreach.",
            "The current app must remain email-first with no autonomous voice expansion.",
        ),
    ),
}


def normalize_manifest_provider_name(provider_name: str | None) -> str:
    return (provider_name or "").strip().lower().replace("-", "_").replace(" ", "_")


def get_execution_provider_manifest_entry(provider_name: str | None) -> ExecutionProviderManifestEntry | None:
    return EXECUTION_PROVIDER_APPROVAL_MANIFEST.get(normalize_manifest_provider_name(provider_name))


def get_execution_provider_approval_packet(provider_name: str | None) -> ExecutionProviderApprovalPacket | None:
    return EXECUTION_PROVIDER_APPROVAL_PACKETS.get(normalize_manifest_provider_name(provider_name))


def list_execution_provider_manifest_entries() -> list[dict[str, Any]]:
    return [
        entry.to_payload()
        for entry in sorted(EXECUTION_PROVIDER_APPROVAL_MANIFEST.values(), key=lambda item: item.name)
    ]


def list_execution_provider_approval_packets() -> list[dict[str, Any]]:
    return [
        packet.to_payload()
        for packet in sorted(EXECUTION_PROVIDER_APPROVAL_PACKETS.values(), key=lambda item: item.provider_name)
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
