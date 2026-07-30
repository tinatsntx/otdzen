from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping


EXECUTION_PROVIDER_MANIFEST_VERSION = "autopilot-execution-provider-manifest-v1"
EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION = "autopilot-execution-provider-approval-packet-v1"
EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION = "autopilot-execution-provider-approval-validation-v1"
EXECUTION_PROVIDER_APPROVAL_APPROVED = "approved"
EXECUTION_PROVIDER_APPROVAL_BLOCKED = "blocked_pending_review"
EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ACCEPTED_STATUSES = frozenset({"accepted", "approved", "satisfied"})
EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ALLOWED_STATUSES = frozenset(
    {"submitted", "accepted", "rejected", "needs_revision"}
)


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
class ExecutionProviderApprovalValidationItem:
    key: str
    label: str
    status: str
    required: bool
    passed: bool
    blocking: bool
    summary: str
    source: str
    evidence: tuple[dict[str, Any], ...] = ()

    def to_payload(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["evidence"] = [dict(record) for record in self.evidence]
        return payload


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


@dataclass(frozen=True)
class ExecutionProviderApprovalValidation:
    provider_name: str
    provider_label: str
    approval_status: str
    approved_for_registration: bool
    ready_for_approval_review: bool
    evidence_score: int
    evidence_score_max: int
    evidence_score_percent: float
    missing_required_count: int
    required_evidence: tuple[ExecutionProviderApprovalValidationItem, ...]
    evidence_records: tuple[dict[str, Any], ...]
    blockers: tuple[str, ...]
    recommendation: str
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "validation_version": EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
            "manifest_version": EXECUTION_PROVIDER_MANIFEST_VERSION,
            "packet_version": EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
            "provider_name": self.provider_name,
            "provider_label": self.provider_label,
            "approval_status": self.approval_status,
            "approved_for_registration": self.approved_for_registration,
            "ready_for_approval_review": self.ready_for_approval_review,
            "evidence_score": self.evidence_score,
            "evidence_score_max": self.evidence_score_max,
            "evidence_score_percent": self.evidence_score_percent,
            "missing_required_count": self.missing_required_count,
            "required_evidence": [item.to_payload() for item in self.required_evidence],
            "evidence_records": [dict(record) for record in self.evidence_records],
            "blockers": list(self.blockers),
            "recommendation": self.recommendation,
            "read_only": self.read_only,
            "non_executing": self.non_executing,
            "live_outbound_enabled": self.live_outbound_enabled,
            "external_provider_enabled": self.external_provider_enabled,
            "creates_outbound_records": self.creates_outbound_records,
            "external_provider_called": self.external_provider_called,
            "outbound_record_created": self.outbound_record_created,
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


_APPROVAL_VALIDATION_REQUIRED_PROOFS: tuple[tuple[str, str, str], ...] = (
    (
        "counsel_compliance_review",
        "Counsel and compliance review",
        "Missing explicit legal/compliance approval for the provider, channel, disclosures, retention, and buyer authorization boundaries.",
    ),
    (
        "channel_specific_controls",
        "Channel-specific controls",
        "Missing channel rules for deliverability, consent, rate limits, terms, opt-out handling, receipts, and failure states.",
    ),
    (
        "policy_middleware_regression_proof",
        "Policy middleware proof",
        "Missing tests proving every provider execution path runs policy middleware before any live delivery or submission.",
    ),
    (
        "no_outbound_side_effect_regression",
        "No-outbound regression proof",
        "Missing regression evidence that blocked validation creates no Conversation, Message, delivery, webform, SMS, voice, chat, payment, or provider-call records.",
    ),
    (
        "evaluation_ci_gate",
        "Evaluation gate in CI",
        "Missing CI-backed evaluator coverage proving provider regressions fail before merge.",
    ),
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
        approval_status=EXECUTION_PROVIDER_APPROVAL_APPROVED,
        adapter_kind="live_email_provider",
        approved_channels=("email",),
        live_outbound_enabled=True,
        external_provider_enabled=True,
        creates_outbound_records=True,
        review_required=False,
        review_ticket="WAVE2-2026-07-30",
        reason=(
            "Code-eligible only through the DB-backed Autopilot dispatch "
            "executor; production runtime flags and provider verification "
            "remain separate launch gates."
        ),
    ),
    "private_email": ExecutionProviderManifestEntry(
        name="private_email",
        approval_status=EXECUTION_PROVIDER_APPROVAL_APPROVED,
        adapter_kind="live_email_provider",
        approved_channels=("email",),
        live_outbound_enabled=True,
        external_provider_enabled=True,
        creates_outbound_records=True,
        review_required=False,
        review_ticket="WAVE2-2026-07-30",
        reason=(
            "Code-eligible only through the DB-backed Autopilot dispatch "
            "executor; production runtime flags and mailbox verification "
            "remain separate launch gates."
        ),
    ),
    "webform": ExecutionProviderManifestEntry(
        name="webform",
        approval_status=EXECUTION_PROVIDER_APPROVAL_APPROVED,
        adapter_kind="live_webform_provider",
        approved_channels=("webform",),
        live_outbound_enabled=True,
        external_provider_enabled=True,
        creates_outbound_records=True,
        review_required=False,
        review_ticket="WAVE2-2026-07-30",
        reason=(
            "Code-eligible only through the DB-backed Autopilot dispatch "
            "executor; production runtime flags and dealer-domain review "
            "remain separate launch gates."
        ),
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
        reason="The guarded adapter is code-eligible; production delivery remains blocked until provider-console, deliverability, credential, and deployment review are complete.",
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
            "Production SendGrid runtime flags remain disabled pending Pass 4.4 verification.",
            "Provider-console evidence has not yet verified domain authentication, suppression, rollback, and inbound signing controls.",
            "The production SENDGRID_API_KEY and webhook signing configuration must be verified without exposing secret values.",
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
        reason="The guarded adapter is code-eligible; production mailbox delivery remains blocked until mailbox authorization, audit, credential, and revocation controls are verified.",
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
            "Production PrivateEmail runtime flags remain disabled pending Pass 4.4 verification.",
            "Mailbox credentials, revocation, sent-folder continuity, and inbound thread reconciliation have not been verified.",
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
        reason="The guarded adapter is code-eligible; production dealer webform submission remains blocked until domain policy, anti-spam, receipt, and canary verification are complete.",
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
            "Production webform runtime flags remain disabled pending Pass 4.4 verification.",
            "Dealer-domain terms, anti-spam controls, and receipt evidence have not been verified.",
            "Live webform execution must enter through the DB-backed dispatch executor, never the legacy operator validation endpoint.",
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


def _coerce_evidence_record(record: Mapping[str, Any]) -> dict[str, Any]:
    provider_name = normalize_manifest_provider_name(str(record.get("provider_name") or ""))
    checklist_key = str(record.get("checklist_key") or "").strip()
    status = str(record.get("status") or "").strip().lower()
    return {
        "id": record.get("id"),
        "provider_name": provider_name,
        "checklist_key": checklist_key,
        "status": status,
        "note": record.get("note"),
        "source_ref": record.get("source_ref"),
        "reviewer": record.get("reviewer"),
        "reviewer_operator_id": record.get("reviewer_operator_id"),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "live_outbound_enabled": False,
        "external_provider_called": False,
        "outbound_record_created": False,
    }


def group_execution_provider_approval_evidence(
    provider_name: str | None,
    evidence_records: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, tuple[dict[str, Any], ...]], tuple[dict[str, Any], ...]]:
    normalized_provider = normalize_manifest_provider_name(provider_name)
    grouped: dict[str, list[dict[str, Any]]] = {}
    flattened: list[dict[str, Any]] = []
    for raw_record in evidence_records:
        record = _coerce_evidence_record(raw_record)
        if not record["provider_name"] or record["provider_name"] != normalized_provider or not record["checklist_key"]:
            continue
        flattened.append(record)
        grouped.setdefault(str(record["checklist_key"]), []).append(record)
    return {key: tuple(records) for key, records in grouped.items()}, tuple(flattened)


def _validation_item_from_packet(
    item: ExecutionProviderApprovalChecklistItem,
    evidence_by_key: Mapping[str, tuple[dict[str, Any], ...]] | None = None,
) -> ExecutionProviderApprovalValidationItem:
    records = tuple((evidence_by_key or {}).get(item.key, ()))
    latest = records[0] if records else None
    latest_status = str((latest or {}).get("status") or "").strip().lower()
    passed = item.status == "approved" or latest_status in EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ACCEPTED_STATUSES
    return ExecutionProviderApprovalValidationItem(
        key=item.key,
        label=item.label,
        status="satisfied" if passed else (latest_status or "missing"),
        required=item.required,
        passed=passed,
        blocking=item.required and not passed,
        summary=item.summary,
        source="approval_evidence" if latest is not None else "approval_packet",
        evidence=records,
    )


def _validation_item_from_required_proof(
    key: str,
    label: str,
    summary: str,
    evidence_by_key: Mapping[str, tuple[dict[str, Any], ...]] | None = None,
) -> ExecutionProviderApprovalValidationItem:
    records = tuple((evidence_by_key or {}).get(key, ()))
    latest = records[0] if records else None
    latest_status = str((latest or {}).get("status") or "").strip().lower()
    passed = latest_status in EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ACCEPTED_STATUSES
    return ExecutionProviderApprovalValidationItem(
        key=key,
        label=label,
        status="satisfied" if passed else (latest_status or "missing"),
        required=True,
        passed=passed,
        blocking=not passed,
        summary=summary,
        source="approval_evidence" if latest is not None else "approval_validator",
        evidence=records,
    )


def validate_execution_provider_approval_packet(
    provider_name: str | None,
    evidence_records: Iterable[Mapping[str, Any]] | None = None,
) -> ExecutionProviderApprovalValidation | None:
    packet = get_execution_provider_approval_packet(provider_name)
    if packet is None:
        return None

    evidence_by_key, normalized_evidence = group_execution_provider_approval_evidence(
        packet.provider_name,
        evidence_records or (),
    )
    packet_items = tuple(_validation_item_from_packet(item, evidence_by_key) for item in packet.required_evidence)
    existing_keys = {item.key for item in packet_items}
    validator_items = tuple(
        _validation_item_from_required_proof(key, label, summary, evidence_by_key)
        for key, label, summary in _APPROVAL_VALIDATION_REQUIRED_PROOFS
        if key not in existing_keys
    )
    required_evidence = packet_items + validator_items
    evidence_score = sum(1 for item in required_evidence if item.passed)
    evidence_score_max = len(required_evidence)
    missing_items = tuple(item for item in required_evidence if item.required and not item.passed)
    ready_for_approval_review = evidence_score_max > 0 and not missing_items

    blockers = [
        f"Execution provider '{packet.provider_name}' remains {packet.approval_status}; registration is not approved.",
        *packet.approval_blockers,
        *[f"Missing required evidence: {item.label}." for item in missing_items],
    ]

    return ExecutionProviderApprovalValidation(
        provider_name=packet.provider_name,
        provider_label=packet.provider_label,
        approval_status=packet.approval_status,
        approved_for_registration=False,
        ready_for_approval_review=ready_for_approval_review,
        evidence_score=evidence_score,
        evidence_score_max=evidence_score_max,
        evidence_score_percent=round(evidence_score / evidence_score_max, 4) if evidence_score_max else 0.0,
        missing_required_count=len(missing_items),
        required_evidence=required_evidence,
        evidence_records=normalized_evidence,
        blockers=tuple(blockers),
        recommendation=(
            "Checklist evidence is complete enough for a separate approval review, but this provider remains blocked until explicit approval."
            if ready_for_approval_review
            else (
                "Keep this provider blocked. Complete counsel, channel, policy, no-outbound, "
                "evaluation, deployment, and buyer-approval evidence before any separate approval review."
            )
        ),
        read_only=packet.read_only,
        non_executing=packet.non_executing,
        live_outbound_enabled=False,
        external_provider_enabled=False,
        creates_outbound_records=False,
        external_provider_called=False,
        outbound_record_created=False,
    )


def list_execution_provider_approval_validations(
    evidence_records: Iterable[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    records = tuple(evidence_records or ())
    validations = [
        validate_execution_provider_approval_packet(packet.provider_name, records)
        for packet in sorted(EXECUTION_PROVIDER_APPROVAL_PACKETS.values(), key=lambda item: item.provider_name)
    ]
    return [validation.to_payload() for validation in validations if validation is not None]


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
