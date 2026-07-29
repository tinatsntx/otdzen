from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from services.messaging.templates import disclosure_present


AUTOPILOT_DISPATCH_APPROVAL_KIND = "autopilot_dispatch_approval"
AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY = "dispatch_approval"
AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION = "autopilot-approval-digest-v1"
AUTOPILOT_APPROVAL_DIGEST_ALGORITHM = "sha256"
TARGET_SET_READY = "ready"
ENVELOPE_SET_PREPARED = "prepared"
ENVELOPE_PREPARED = "prepared"
APPROVABLE_TARGET_STATUSES = frozenset({"included", "review_required"})
DISPATCH_CHANNEL_ALIASES = {
    "email_draft_review": "email",
}


class AutopilotApprovalDigestError(ValueError):
    """Raised when an approval scope cannot be represented safely."""


@dataclass(frozen=True)
class AutopilotApprovalEnvelope:
    target_envelope_id: int
    target_id: int
    dealer_id: int
    contact_point_id: int | None
    channel: str
    recipient_reference: str
    subject: str
    final_disclosed_body: str
    template_id: str
    template_version: str
    draft_fingerprint: str
    policy_allowed: bool
    policy_version: str
    policy_checked_template_id: str
    policy_checked_template_version: str
    policy_checked_draft_fingerprint: str
    status: str = ENVELOPE_PREPARED
    target_status: str = "included"
    recommended_order: int = 1


@dataclass(frozen=True)
class AutopilotApprovalScope:
    buyer_id: int
    vehicle_request_id: int
    activation_request_id: int
    outreach_run_id: int
    target_set_id: int
    target_set_fingerprint: str
    target_set_status: str
    envelope_set_id: int
    envelope_set_fingerprint: str
    envelope_set_status: str
    target_otd: object
    walk_away_otd: object
    envelopes: tuple[AutopilotApprovalEnvelope, ...]


@dataclass(frozen=True)
class AutopilotApprovalDigest:
    digest: str
    canonical_payload: dict[str, Any]
    gate_metadata: dict[str, Any]


@dataclass(frozen=True)
class AutopilotApprovalDigestValidation:
    valid: bool
    reasons: tuple[str, ...]
    expected_digest: str | None = None
    stored_digest: str | None = None


def _stable_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )


def _sha256_text(value: str) -> str:
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


def _safe_status(value: Any) -> str:
    if hasattr(value, "value"):
        return str(value.value)
    return str(value or "")


def _required_positive_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise AutopilotApprovalDigestError(f"{field_name}_missing")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise AutopilotApprovalDigestError(f"{field_name}_missing") from exc
    if parsed <= 0:
        raise AutopilotApprovalDigestError(f"{field_name}_missing")
    return parsed


def _required_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AutopilotApprovalDigestError(f"{field_name}_missing")
    return value


def _canonical_money(value: Any, field_name: str) -> str:
    if isinstance(value, bool) or value is None:
        raise AutopilotApprovalDigestError(f"{field_name}_missing")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise AutopilotApprovalDigestError(f"{field_name}_invalid") from exc
    if not amount.is_finite() or amount < 0:
        raise AutopilotApprovalDigestError(f"{field_name}_invalid")
    return format(amount.quantize(Decimal("0.01")), "f")


def _dispatch_channel(value: Any) -> str:
    channel = _required_text(value, "channel")
    return DISPATCH_CHANNEL_ALIASES.get(channel, channel)


def _canonical_envelope(
    envelope: AutopilotApprovalEnvelope,
) -> dict[str, Any]:
    target_envelope_id = _required_positive_int(
        envelope.target_envelope_id,
        "target_envelope_id",
    )
    target_id = _required_positive_int(envelope.target_id, "target_id")
    dealer_id = _required_positive_int(envelope.dealer_id, "dealer_id")
    contact_point_id = (
        _required_positive_int(envelope.contact_point_id, "contact_point_id")
        if envelope.contact_point_id is not None
        else None
    )
    recommended_order = _required_positive_int(
        envelope.recommended_order,
        "recommended_order",
    )
    channel = _dispatch_channel(envelope.channel)
    recipient_reference = _required_text(
        envelope.recipient_reference,
        "recipient_reference",
    )
    subject = _required_text(envelope.subject, "subject")
    final_disclosed_body = _required_text(
        envelope.final_disclosed_body,
        "final_disclosed_body",
    )
    template_id = _required_text(envelope.template_id, "template_id")
    template_version = _required_text(
        envelope.template_version,
        "template_version",
    )
    draft_fingerprint = _required_text(
        envelope.draft_fingerprint,
        "draft_fingerprint",
    )
    policy_version = _required_text(
        envelope.policy_version,
        "policy_version",
    )
    policy_checked_template_id = _required_text(
        envelope.policy_checked_template_id,
        "policy_checked_template_id",
    )
    policy_checked_template_version = _required_text(
        envelope.policy_checked_template_version,
        "policy_checked_template_version",
    )
    policy_checked_draft_fingerprint = _required_text(
        envelope.policy_checked_draft_fingerprint,
        "policy_checked_draft_fingerprint",
    )

    if envelope.status != ENVELOPE_PREPARED:
        raise AutopilotApprovalDigestError("target_envelope_not_prepared")
    if envelope.target_status not in APPROVABLE_TARGET_STATUSES:
        raise AutopilotApprovalDigestError("dealer_target_not_approvable")
    if envelope.policy_allowed is not True:
        raise AutopilotApprovalDigestError("policy_not_allowed")
    if not disclosure_present(final_disclosed_body):
        raise AutopilotApprovalDigestError("disclosure_missing")
    if policy_checked_template_id != template_id:
        raise AutopilotApprovalDigestError(
            "policy_checked_template_id_mismatch"
        )
    if policy_checked_template_version != template_version:
        raise AutopilotApprovalDigestError(
            "policy_checked_template_version_mismatch"
        )
    if policy_checked_draft_fingerprint != draft_fingerprint:
        raise AutopilotApprovalDigestError(
            "policy_checked_draft_fingerprint_mismatch"
        )

    return {
        "target_envelope_id": target_envelope_id,
        "target_id": target_id,
        "dealer_id": dealer_id,
        "contact_point_id": contact_point_id,
        "contact_reference": (
            f"contact_point:{contact_point_id}"
            if contact_point_id is not None
            else f"dealer:{dealer_id}:primary_email"
        ),
        "target_status": envelope.target_status,
        "recommended_order": recommended_order,
        "channel": channel,
        "recipient_reference_sha256": _sha256_text(recipient_reference),
        "subject_sha256": _sha256_text(subject),
        "final_disclosed_body_sha256": _sha256_text(final_disclosed_body),
        "template_id": template_id,
        "template_version": template_version,
        "draft_fingerprint": draft_fingerprint,
        "policy": {
            "allowed": True,
            "version": policy_version,
            "checked_template_id": policy_checked_template_id,
            "checked_template_version": policy_checked_template_version,
            "checked_draft_fingerprint": policy_checked_draft_fingerprint,
        },
    }


def _canonical_scope(scope: AutopilotApprovalScope) -> dict[str, Any]:
    buyer_id = _required_positive_int(scope.buyer_id, "buyer_id")
    vehicle_request_id = _required_positive_int(
        scope.vehicle_request_id,
        "vehicle_request_id",
    )
    activation_request_id = _required_positive_int(
        scope.activation_request_id,
        "activation_request_id",
    )
    outreach_run_id = _required_positive_int(
        scope.outreach_run_id,
        "outreach_run_id",
    )
    target_set_id = _required_positive_int(
        scope.target_set_id,
        "target_set_id",
    )
    target_set_fingerprint = _required_text(
        scope.target_set_fingerprint,
        "target_set_fingerprint",
    )
    envelope_set_id = _required_positive_int(
        scope.envelope_set_id,
        "envelope_set_id",
    )
    envelope_set_fingerprint = _required_text(
        scope.envelope_set_fingerprint,
        "envelope_set_fingerprint",
    )
    if scope.target_set_status != TARGET_SET_READY:
        raise AutopilotApprovalDigestError("target_set_not_ready")
    if scope.envelope_set_status != ENVELOPE_SET_PREPARED:
        raise AutopilotApprovalDigestError("envelope_set_not_prepared")
    if not scope.envelopes:
        raise AutopilotApprovalDigestError("target_envelopes_missing")

    canonical_envelopes = sorted(
        (_canonical_envelope(envelope) for envelope in scope.envelopes),
        key=lambda envelope: envelope["target_envelope_id"],
    )
    envelope_ids = [
        envelope["target_envelope_id"] for envelope in canonical_envelopes
    ]
    if len(envelope_ids) != len(set(envelope_ids)):
        raise AutopilotApprovalDigestError("duplicate_target_envelope_id")
    target_otd = _canonical_money(scope.target_otd, "target_otd")
    walk_away_otd = _canonical_money(
        scope.walk_away_otd,
        "walk_away_otd",
    )
    if Decimal(walk_away_otd) < Decimal(target_otd):
        raise AutopilotApprovalDigestError(
            "walk_away_otd_below_target_otd"
        )

    return {
        "schema_version": AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION,
        "buyer_id": buyer_id,
        "vehicle_request_id": vehicle_request_id,
        "activation_request_id": activation_request_id,
        "outreach_run_id": outreach_run_id,
        "target_set": {
            "id": target_set_id,
            "fingerprint_sha256": _sha256_text(target_set_fingerprint),
            "status": TARGET_SET_READY,
        },
        "envelope_set": {
            "id": envelope_set_id,
            "fingerprint_sha256": _sha256_text(envelope_set_fingerprint),
            "status": ENVELOPE_SET_PREPARED,
        },
        "buyer_price_envelope": {
            "currency": "usd",
            "target_otd": target_otd,
            "walk_away_otd": walk_away_otd,
        },
        "ordered_target_envelope_ids": envelope_ids,
        "envelopes": canonical_envelopes,
    }


def _gate_metadata(
    canonical_payload: dict[str, Any],
    *,
    digest: str,
) -> dict[str, Any]:
    envelope_summaries = [
        {
            "target_envelope_id": envelope["target_envelope_id"],
            "target_id": envelope["target_id"],
            "dealer_id": envelope["dealer_id"],
            "contact_point_id": envelope["contact_point_id"],
            "contact_reference": envelope["contact_reference"],
            "target_status": envelope["target_status"],
            "recommended_order": envelope["recommended_order"],
            "channel": envelope["channel"],
            "recipient_reference_sha256": envelope[
                "recipient_reference_sha256"
            ],
            "subject_sha256": envelope["subject_sha256"],
            "final_disclosed_body_sha256": envelope[
                "final_disclosed_body_sha256"
            ],
            "template_id": envelope["template_id"],
            "template_version": envelope["template_version"],
            "draft_fingerprint": envelope["draft_fingerprint"],
            "policy_allowed": envelope["policy"]["allowed"],
            "policy_version": envelope["policy"]["version"],
        }
        for envelope in canonical_payload["envelopes"]
    ]
    return {
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY: {
            "kind": AUTOPILOT_DISPATCH_APPROVAL_KIND,
            "approval_digest_schema_version": (
                AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION
            ),
            "approval_digest_algorithm": (
                AUTOPILOT_APPROVAL_DIGEST_ALGORITHM
            ),
            "approval_digest": digest,
            "buyer_id": canonical_payload["buyer_id"],
            "vehicle_request_id": canonical_payload["vehicle_request_id"],
            "activation_request_id": canonical_payload[
                "activation_request_id"
            ],
            "outreach_run_id": canonical_payload["outreach_run_id"],
            "target_set_id": canonical_payload["target_set"]["id"],
            "target_set_fingerprint_sha256": canonical_payload["target_set"][
                "fingerprint_sha256"
            ],
            "envelope_set_id": canonical_payload["envelope_set"]["id"],
            "envelope_set_fingerprint_sha256": canonical_payload[
                "envelope_set"
            ]["fingerprint_sha256"],
            "buyer_price_envelope": canonical_payload[
                "buyer_price_envelope"
            ],
            "ordered_target_envelope_ids": canonical_payload[
                "ordered_target_envelope_ids"
            ],
            "envelope_count": len(envelope_summaries),
            "envelope_summaries": envelope_summaries,
            "raw_contact_value_included": False,
            "raw_message_subject_included": False,
            "raw_message_body_included": False,
        }
    }


def build_autopilot_approval_digest(
    scope: AutopilotApprovalScope,
) -> AutopilotApprovalDigest:
    canonical_payload = _canonical_scope(scope)
    digest = hashlib.sha256(
        _stable_json(canonical_payload).encode("utf-8")
    ).hexdigest()
    return AutopilotApprovalDigest(
        digest=digest,
        canonical_payload=canonical_payload,
        gate_metadata=_gate_metadata(canonical_payload, digest=digest),
    )


def approval_envelope_from_records(
    *,
    envelope: Any,
    target: Any,
    recipient_reference: str,
    final_disclosed_body: str,
) -> AutopilotApprovalEnvelope:
    if _required_positive_int(
        getattr(envelope, "target_id", None),
        "target_id",
    ) != _required_positive_int(getattr(target, "id", None), "target_id"):
        raise AutopilotApprovalDigestError("target_reference_mismatch")
    if _required_positive_int(
        getattr(envelope, "dealer_id", None),
        "dealer_id",
    ) != _required_positive_int(getattr(target, "dealer_id", None), "dealer_id"):
        raise AutopilotApprovalDigestError("dealer_reference_mismatch")
    if _required_text(
        getattr(envelope, "channel", None),
        "channel",
    ) != _required_text(getattr(target, "channel", None), "channel"):
        raise AutopilotApprovalDigestError("channel_reference_mismatch")

    policy = getattr(envelope, "policy_decision_json", None)
    if not isinstance(policy, Mapping):
        policy = {}
    return AutopilotApprovalEnvelope(
        target_envelope_id=getattr(envelope, "id", None),
        target_id=getattr(envelope, "target_id", None),
        dealer_id=getattr(envelope, "dealer_id", None),
        contact_point_id=getattr(target, "contact_point_id", None),
        channel=_dispatch_channel(getattr(envelope, "channel", None)),
        recipient_reference=recipient_reference,
        subject=getattr(envelope, "subject_preview", None),
        final_disclosed_body=final_disclosed_body,
        template_id=getattr(envelope, "template_id", None),
        template_version=getattr(envelope, "template_version", None),
        draft_fingerprint=getattr(envelope, "draft_fingerprint", None),
        policy_allowed=policy.get("allowed"),
        policy_version=policy.get("policy_version"),
        policy_checked_template_id=policy.get(
            "policy_checked_template_id"
        ),
        policy_checked_template_version=policy.get(
            "policy_checked_template_version"
        ),
        policy_checked_draft_fingerprint=policy.get(
            "policy_checked_draft_fingerprint"
        ),
        status=getattr(envelope, "status", None),
        target_status=getattr(target, "status", None),
        recommended_order=getattr(target, "recommended_order", None),
    )


def approval_scope_from_records(
    *,
    activation: Any,
    run: Any,
    target_set: Any,
    envelope_set: Any,
    envelopes: Iterable[AutopilotApprovalEnvelope],
    target_otd: Any,
    walk_away_otd: Any,
) -> AutopilotApprovalScope:
    if getattr(run, "activation_request_id", None) != getattr(
        activation,
        "id",
        None,
    ):
        raise AutopilotApprovalDigestError("run_activation_reference_mismatch")
    if getattr(target_set, "activation_request_id", None) != getattr(
        activation,
        "id",
        None,
    ):
        raise AutopilotApprovalDigestError(
            "target_set_activation_reference_mismatch"
        )
    if getattr(target_set, "outreach_run_id", None) != getattr(run, "id", None):
        raise AutopilotApprovalDigestError("target_set_run_reference_mismatch")
    if getattr(envelope_set, "activation_request_id", None) != getattr(
        activation,
        "id",
        None,
    ):
        raise AutopilotApprovalDigestError(
            "envelope_set_activation_reference_mismatch"
        )
    if getattr(envelope_set, "outreach_run_id", None) != getattr(
        run,
        "id",
        None,
    ):
        raise AutopilotApprovalDigestError(
            "envelope_set_run_reference_mismatch"
        )
    if getattr(envelope_set, "target_set_id", None) != getattr(
        target_set,
        "id",
        None,
    ):
        raise AutopilotApprovalDigestError(
            "envelope_set_target_set_reference_mismatch"
        )

    buyer_ids = {
        getattr(activation, "buyer_id", None),
        getattr(run, "buyer_id", None),
        getattr(target_set, "buyer_id", None),
        getattr(envelope_set, "buyer_id", None),
    }
    request_ids = {
        getattr(activation, "vehicle_request_id", None),
        getattr(run, "vehicle_request_id", None),
        getattr(target_set, "vehicle_request_id", None),
        getattr(envelope_set, "vehicle_request_id", None),
    }
    if len(buyer_ids) != 1:
        raise AutopilotApprovalDigestError("buyer_reference_mismatch")
    if len(request_ids) != 1:
        raise AutopilotApprovalDigestError("vehicle_request_reference_mismatch")

    return AutopilotApprovalScope(
        buyer_id=getattr(activation, "buyer_id", None),
        vehicle_request_id=getattr(
            activation,
            "vehicle_request_id",
            None,
        ),
        activation_request_id=getattr(activation, "id", None),
        outreach_run_id=getattr(run, "id", None),
        target_set_id=getattr(target_set, "id", None),
        target_set_fingerprint=getattr(
            target_set,
            "idempotency_key",
            None,
        ),
        target_set_status=getattr(target_set, "status", None),
        envelope_set_id=getattr(envelope_set, "id", None),
        envelope_set_fingerprint=getattr(
            envelope_set,
            "idempotency_key",
            None,
        ),
        envelope_set_status=getattr(envelope_set, "status", None),
        target_otd=target_otd,
        walk_away_otd=walk_away_otd,
        envelopes=tuple(envelopes),
    )


def _metadata_value_matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, Mapping):
            return False
        return all(
            key in actual and _metadata_value_matches(actual[key], value)
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(
            _metadata_value_matches(actual_item, expected_item)
            for actual_item, expected_item in zip(actual, expected)
        )
    return actual == expected


def validate_autopilot_approval_digest(
    *,
    approval_gate: Any,
    current_scope: AutopilotApprovalScope,
) -> AutopilotApprovalDigestValidation:
    reasons: list[str] = []
    if approval_gate is None:
        return AutopilotApprovalDigestValidation(
            valid=False,
            reasons=("approval_gate_missing",),
        )

    if _safe_status(getattr(approval_gate, "status", None)) != "approved":
        reasons.append("approval_gate_not_approved")
    if getattr(approval_gate, "resolved_at", None) is None:
        reasons.append("approval_gate_not_resolved")
    if getattr(approval_gate, "decided_at", None) is None:
        reasons.append("approval_gate_decision_timestamp_missing")
    if _safe_status(getattr(approval_gate, "gate_type", None)) != (
        "outbound_message"
    ):
        reasons.append("approval_gate_type_mismatch")
    if getattr(approval_gate, "buyer_id", None) != current_scope.buyer_id:
        reasons.append("approval_gate_buyer_mismatch")
    if getattr(approval_gate, "vehicle_request_id", None) != (
        current_scope.vehicle_request_id
    ):
        reasons.append("approval_gate_vehicle_request_mismatch")

    gate_metadata = getattr(approval_gate, "metadata_json", None)
    if not isinstance(gate_metadata, Mapping):
        gate_metadata = {}
        reasons.append("approval_digest_metadata_missing")
    digest_metadata = gate_metadata.get(
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
    )
    if not isinstance(digest_metadata, Mapping):
        digest_metadata = {}
        reasons.append("approval_digest_metadata_missing")

    try:
        expected = build_autopilot_approval_digest(current_scope)
    except AutopilotApprovalDigestError as exc:
        reasons.append(f"current_scope_invalid:{exc}")
        return AutopilotApprovalDigestValidation(
            valid=False,
            reasons=tuple(dict.fromkeys(reasons)),
            stored_digest=(
                str(digest_metadata.get("approval_digest"))
                if digest_metadata.get("approval_digest")
                else None
            ),
        )

    stored_digest_value = digest_metadata.get("approval_digest")
    stored_digest = (
        str(stored_digest_value) if stored_digest_value is not None else None
    )
    if not stored_digest:
        reasons.append("approval_digest_missing")
    elif not hmac.compare_digest(stored_digest, expected.digest):
        reasons.append("approval_digest_mismatch")

    if not _metadata_value_matches(gate_metadata, expected.gate_metadata):
        reasons.append("approval_digest_metadata_mismatch")

    return AutopilotApprovalDigestValidation(
        valid=not reasons,
        reasons=tuple(dict.fromkeys(reasons)),
        expected_digest=expected.digest,
        stored_digest=stored_digest,
    )


def autopilot_approval_digest_record_values(
    *,
    approval_gate: Any,
    scope: AutopilotApprovalScope,
) -> dict[str, Any]:
    validation = validate_autopilot_approval_digest(
        approval_gate=approval_gate,
        current_scope=scope,
    )
    if not validation.valid or validation.expected_digest is None:
        joined_reasons = ",".join(validation.reasons)
        raise AutopilotApprovalDigestError(
            f"approval_gate_digest_invalid:{joined_reasons}"
        )
    approval_gate_id = _required_positive_int(
        getattr(approval_gate, "id", None),
        "approval_gate_id",
    )
    approved_at = getattr(approval_gate, "decided_at", None)
    if approved_at is None:
        raise AutopilotApprovalDigestError("approved_at_missing")
    return {
        "buyer_id": scope.buyer_id,
        "vehicle_request_id": scope.vehicle_request_id,
        "outreach_run_id": scope.outreach_run_id,
        "approval_gate_id": approval_gate_id,
        "approval_digest": validation.expected_digest,
        "digest_algorithm": AUTOPILOT_APPROVAL_DIGEST_ALGORITHM,
        "schema_version": AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION,
        "approved_at": approved_at,
    }


def validate_persisted_autopilot_approval_digest(
    *,
    approval_gate: Any,
    approval_digest_record: Any,
    current_scope: AutopilotApprovalScope,
) -> AutopilotApprovalDigestValidation:
    gate_validation = validate_autopilot_approval_digest(
        approval_gate=approval_gate,
        current_scope=current_scope,
    )
    reasons = list(gate_validation.reasons)
    if approval_digest_record is None:
        reasons.append("approval_digest_record_missing")
        return AutopilotApprovalDigestValidation(
            valid=False,
            reasons=tuple(dict.fromkeys(reasons)),
            expected_digest=gate_validation.expected_digest,
            stored_digest=gate_validation.stored_digest,
        )

    expected_digest = gate_validation.expected_digest
    record_digest_value = getattr(
        approval_digest_record,
        "approval_digest",
        None,
    )
    record_digest = (
        str(record_digest_value) if record_digest_value is not None else None
    )
    if not record_digest:
        reasons.append("approval_digest_record_value_missing")
    elif expected_digest is None or not hmac.compare_digest(
        record_digest,
        expected_digest,
    ):
        reasons.append("approval_digest_record_mismatch")

    gate_id = getattr(approval_gate, "id", None)
    if getattr(approval_digest_record, "approval_gate_id", None) != gate_id:
        reasons.append("approval_digest_record_gate_mismatch")
    if getattr(approval_digest_record, "buyer_id", None) != (
        current_scope.buyer_id
    ):
        reasons.append("approval_digest_record_buyer_mismatch")
    if getattr(approval_digest_record, "vehicle_request_id", None) != (
        current_scope.vehicle_request_id
    ):
        reasons.append("approval_digest_record_vehicle_request_mismatch")
    if getattr(approval_digest_record, "outreach_run_id", None) != (
        current_scope.outreach_run_id
    ):
        reasons.append("approval_digest_record_run_mismatch")
    if getattr(approval_digest_record, "digest_algorithm", None) != (
        AUTOPILOT_APPROVAL_DIGEST_ALGORITHM
    ):
        reasons.append("approval_digest_record_algorithm_mismatch")
    if getattr(approval_digest_record, "schema_version", None) != (
        AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION
    ):
        reasons.append("approval_digest_record_schema_mismatch")

    approved_at = getattr(approval_digest_record, "approved_at", None)
    gate_decided_at = getattr(approval_gate, "decided_at", None)
    if approved_at is None:
        reasons.append("approval_digest_record_approved_at_missing")
    elif gate_decided_at is None or approved_at != gate_decided_at:
        reasons.append("approval_digest_record_approved_at_mismatch")

    return AutopilotApprovalDigestValidation(
        valid=not reasons,
        reasons=tuple(dict.fromkeys(reasons)),
        expected_digest=expected_digest,
        stored_digest=record_digest,
    )


__all__ = [
    "AUTOPILOT_APPROVAL_DIGEST_ALGORITHM",
    "AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION",
    "AUTOPILOT_DISPATCH_APPROVAL_KIND",
    "AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY",
    "AutopilotApprovalDigest",
    "AutopilotApprovalDigestError",
    "AutopilotApprovalDigestValidation",
    "AutopilotApprovalEnvelope",
    "AutopilotApprovalScope",
    "approval_envelope_from_records",
    "approval_scope_from_records",
    "autopilot_approval_digest_record_values",
    "build_autopilot_approval_digest",
    "validate_autopilot_approval_digest",
    "validate_persisted_autopilot_approval_digest",
]
