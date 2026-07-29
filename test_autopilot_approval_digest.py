from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from packages.db.models import (
    AutopilotDealerTarget,
    AutopilotTargetEnvelope,
)
from services.messaging.templates import disclosure_footer
from services.policy.middleware import OUTBOUND_MESSAGE_POLICY_VERSION
from services.orchestrator.autopilot_approval_digest import (
    AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION,
    AUTOPILOT_DISPATCH_APPROVAL_KIND,
    AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY,
    AutopilotApprovalDigestError,
    AutopilotApprovalEnvelope,
    AutopilotApprovalScope,
    approval_envelope_from_records,
    approval_scope_from_records,
    autopilot_approval_digest_record_values,
    build_autopilot_approval_digest,
    validate_autopilot_approval_digest,
    validate_persisted_autopilot_approval_digest,
)


POLICY_VERSION = OUTBOUND_MESSAGE_POLICY_VERSION
SUBJECT = "OTD quote request: 2026 Honda CR-V"
BODY = f"Please send an itemized OTD quote.\n\n{disclosure_footer()}"
RECIPIENT = "internet-sales@example-dealer.test"


def _envelope(
    *,
    target_envelope_id: int = 501,
    target_id: int = 401,
    dealer_id: int = 301,
    contact_point_id: int = 201,
    channel: str = "email",
    recipient_reference: str = RECIPIENT,
    subject: str = SUBJECT,
    final_disclosed_body: str = BODY,
    template_id: str = "autopilot-kickoff",
    template_version: str = "v3",
    draft_fingerprint: str = "sha256:draft-501",
    policy_allowed: bool = True,
    policy_version: str = POLICY_VERSION,
    policy_checked_template_id: str | None = None,
    policy_checked_template_version: str | None = None,
    policy_checked_draft_fingerprint: str | None = None,
    status: str = "prepared",
    target_status: str = "included",
    recommended_order: int = 1,
) -> AutopilotApprovalEnvelope:
    return AutopilotApprovalEnvelope(
        target_envelope_id=target_envelope_id,
        target_id=target_id,
        dealer_id=dealer_id,
        contact_point_id=contact_point_id,
        channel=channel,
        recipient_reference=recipient_reference,
        subject=subject,
        final_disclosed_body=final_disclosed_body,
        template_id=template_id,
        template_version=template_version,
        draft_fingerprint=draft_fingerprint,
        policy_allowed=policy_allowed,
        policy_version=policy_version,
        policy_checked_template_id=(
            template_id
            if policy_checked_template_id is None
            else policy_checked_template_id
        ),
        policy_checked_template_version=(
            template_version
            if policy_checked_template_version is None
            else policy_checked_template_version
        ),
        policy_checked_draft_fingerprint=(
            draft_fingerprint
            if policy_checked_draft_fingerprint is None
            else policy_checked_draft_fingerprint
        ),
        status=status,
        target_status=target_status,
        recommended_order=recommended_order,
    )


def _scope(
    *,
    buyer_id: int = 11,
    vehicle_request_id: int = 21,
    activation_request_id: int = 31,
    outreach_run_id: int = 41,
    target_set_id: int = 51,
    target_set_fingerprint: str = "target-set-idempotency-v1",
    target_set_status: str = "ready",
    envelope_set_id: int = 61,
    envelope_set_fingerprint: str = "envelope-set-idempotency-v1",
    envelope_set_status: str = "prepared",
    target_otd: float = 31_500.0,
    walk_away_otd: float = 33_000.0,
    envelopes: tuple[AutopilotApprovalEnvelope, ...] | None = None,
) -> AutopilotApprovalScope:
    return AutopilotApprovalScope(
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
        activation_request_id=activation_request_id,
        outreach_run_id=outreach_run_id,
        target_set_id=target_set_id,
        target_set_fingerprint=target_set_fingerprint,
        target_set_status=target_set_status,
        envelope_set_id=envelope_set_id,
        envelope_set_fingerprint=envelope_set_fingerprint,
        envelope_set_status=envelope_set_status,
        target_otd=target_otd,
        walk_away_otd=walk_away_otd,
        envelopes=envelopes or (_envelope(),),
    )


def _approved_gate(
    scope: AutopilotApprovalScope,
    *,
    metadata: dict | None = None,
    status: str = "approved",
    gate_type: str = "outbound_message",
    resolved: bool = True,
    decided: bool = True,
) -> SimpleNamespace:
    digest = build_autopilot_approval_digest(scope)
    now = datetime(2026, 7, 29, tzinfo=timezone.utc)
    default_metadata = {
        "kind": "autopilot_target_envelope_review",
        "envelope_set_id": scope.envelope_set_id,
        "target_set_id": scope.target_set_id,
        **digest.gate_metadata,
    }
    return SimpleNamespace(
        id=71,
        buyer_id=scope.buyer_id,
        vehicle_request_id=scope.vehicle_request_id,
        status=status,
        gate_type=gate_type,
        resolved_at=now if resolved else None,
        decided_at=now if decided else None,
        metadata_json=metadata if metadata is not None else default_metadata,
    )


def test_digest_is_deterministic_and_envelopes_are_ordered_by_id() -> None:
    first = _envelope()
    second = _envelope(
        target_envelope_id=502,
        target_id=402,
        dealer_id=302,
        contact_point_id=202,
        recipient_reference="quotes@another-dealer.test",
        draft_fingerprint="sha256:draft-502",
    )

    forward = build_autopilot_approval_digest(
        _scope(envelopes=(first, second))
    )
    reversed_input = build_autopilot_approval_digest(
        _scope(envelopes=(second, first))
    )

    assert forward.digest == reversed_input.digest
    assert forward.canonical_payload["ordered_target_envelope_ids"] == [
        501,
        502,
    ]
    digest_metadata = reversed_input.gate_metadata[
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
    ]
    assert digest_metadata["ordered_target_envelope_ids"] == [501, 502]


def test_gate_metadata_is_redacted_and_contains_only_hashes_for_copy() -> None:
    digest = build_autopilot_approval_digest(_scope())
    serialized_metadata = json.dumps(digest.gate_metadata, sort_keys=True)
    serialized_canonical = json.dumps(digest.canonical_payload, sort_keys=True)

    digest_metadata = digest.gate_metadata[
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
    ]
    assert digest_metadata["kind"] == AUTOPILOT_DISPATCH_APPROVAL_KIND
    assert (
        digest_metadata["approval_digest_schema_version"]
        == AUTOPILOT_APPROVAL_DIGEST_SCHEMA_VERSION
    )
    assert len(digest.digest) == 64
    assert digest.digest == digest.digest.lower()
    assert all(character in "0123456789abcdef" for character in digest.digest)
    assert digest_metadata["raw_contact_value_included"] is False
    assert digest_metadata["raw_message_subject_included"] is False
    assert digest_metadata["raw_message_body_included"] is False
    for raw_value in (RECIPIENT, SUBJECT, BODY):
        assert raw_value not in serialized_metadata
        assert raw_value not in serialized_canonical
    summary = digest_metadata["envelope_summaries"][0]
    assert summary["recipient_reference_sha256"].startswith("sha256:")
    assert summary["subject_sha256"].startswith("sha256:")
    assert summary["final_disclosed_body_sha256"].startswith("sha256:")


@pytest.mark.parametrize(
    ("field_name", "replacement"),
    [
        ("buyer_id", 12),
        ("vehicle_request_id", 22),
        ("activation_request_id", 32),
        ("outreach_run_id", 42),
        ("target_set_id", 52),
        ("target_set_fingerprint", "target-set-idempotency-v2"),
        ("envelope_set_id", 62),
        ("envelope_set_fingerprint", "envelope-set-idempotency-v2"),
    ],
)
def test_scope_reference_mutation_invalidates_approval(
    field_name: str,
    replacement: object,
) -> None:
    approved_scope = _scope()
    gate = _approved_gate(approved_scope)
    changed_scope = replace(approved_scope, **{field_name: replacement})

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=changed_scope,
    )

    assert result.valid is False
    assert "approval_digest_mismatch" in result.reasons
    assert "approval_digest_metadata_mismatch" in result.reasons


@pytest.mark.parametrize(
    ("field_name", "replacement"),
    [
        ("target_otd", 31_750.0),
        ("walk_away_otd", 33_250.0),
    ],
)
def test_changed_buyer_price_envelope_invalidates_approval(
    field_name: str,
    replacement: float,
) -> None:
    approved_scope = _scope()
    gate = _approved_gate(approved_scope)
    changed_scope = replace(
        approved_scope,
        **{field_name: replacement},
    )

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=changed_scope,
    )

    assert result.valid is False
    assert "approval_digest_mismatch" in result.reasons
    assert "approval_digest_metadata_mismatch" in result.reasons


def test_walk_away_below_target_fails_closed() -> None:
    with pytest.raises(
        AutopilotApprovalDigestError,
        match="walk_away_otd_below_target_otd",
    ):
        build_autopilot_approval_digest(
            _scope(target_otd=34_000.0, walk_away_otd=33_000.0)
        )


@pytest.mark.parametrize(
    "mutator",
    [
        lambda envelope: replace(envelope, target_envelope_id=599),
        lambda envelope: replace(envelope, target_id=499),
        lambda envelope: replace(envelope, dealer_id=399),
        lambda envelope: replace(envelope, contact_point_id=299),
        lambda envelope: replace(envelope, target_status="review_required"),
        lambda envelope: replace(envelope, recommended_order=2),
        lambda envelope: replace(envelope, channel="webform"),
        lambda envelope: replace(
            envelope,
            recipient_reference="sales@changed-dealer.test",
        ),
        lambda envelope: replace(envelope, subject=f"{SUBJECT} updated"),
        lambda envelope: replace(
            envelope,
            final_disclosed_body=f"{BODY}\nOne exact-copy change.",
        ),
        lambda envelope: replace(
            envelope,
            template_id="autopilot-kickoff-v2",
            policy_checked_template_id="autopilot-kickoff-v2",
        ),
        lambda envelope: replace(
            envelope,
            template_version="v4",
            policy_checked_template_version="v4",
        ),
        lambda envelope: replace(
            envelope,
            draft_fingerprint="sha256:draft-501-updated",
            policy_checked_draft_fingerprint=(
                "sha256:draft-501-updated"
            ),
        ),
        lambda envelope: replace(
            envelope,
            policy_version="outbound-message-policy-v2",
        ),
    ],
)
def test_every_material_envelope_mutation_invalidates_approval(
    mutator,
) -> None:
    approved_scope = _scope()
    gate = _approved_gate(approved_scope)
    changed_envelope = mutator(approved_scope.envelopes[0])
    changed_scope = replace(
        approved_scope,
        envelopes=(changed_envelope,),
    )

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=changed_scope,
    )

    assert result.valid is False
    assert "approval_digest_mismatch" in result.reasons


@pytest.mark.parametrize(
    ("field_name", "replacement", "expected_reason"),
    [
        (
            "recipient_reference",
            "",
            "current_scope_invalid:recipient_reference_missing",
        ),
        ("subject", "", "current_scope_invalid:subject_missing"),
        (
            "final_disclosed_body",
            "",
            "current_scope_invalid:final_disclosed_body_missing",
        ),
        (
            "template_id",
            "",
            "current_scope_invalid:template_id_missing",
        ),
        (
            "template_version",
            "",
            "current_scope_invalid:template_version_missing",
        ),
        (
            "draft_fingerprint",
            "",
            "current_scope_invalid:draft_fingerprint_missing",
        ),
        (
            "policy_version",
            "",
            "current_scope_invalid:policy_version_missing",
        ),
        (
            "policy_allowed",
            False,
            "current_scope_invalid:policy_not_allowed",
        ),
        (
            "status",
            "blocked",
            "current_scope_invalid:target_envelope_not_prepared",
        ),
        (
            "target_status",
            "blocked",
            "current_scope_invalid:dealer_target_not_approvable",
        ),
    ],
)
def test_missing_or_blocked_envelope_fields_fail_closed(
    field_name: str,
    replacement: object,
    expected_reason: str,
) -> None:
    approved_scope = _scope()
    gate = _approved_gate(approved_scope)
    changed_envelope = replace(
        approved_scope.envelopes[0],
        **{field_name: replacement},
    )
    changed_scope = replace(
        approved_scope,
        envelopes=(changed_envelope,),
    )

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=changed_scope,
    )

    assert result.valid is False
    assert expected_reason in result.reasons


def test_policy_checked_fingerprint_mismatch_fails_closed() -> None:
    approved_scope = _scope()
    gate = _approved_gate(approved_scope)
    changed = replace(
        approved_scope.envelopes[0],
        policy_checked_draft_fingerprint="sha256:different-draft",
    )

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=replace(approved_scope, envelopes=(changed,)),
    )

    assert result.valid is False
    assert (
        "current_scope_invalid:"
        "policy_checked_draft_fingerprint_mismatch"
    ) in result.reasons


@pytest.mark.parametrize(
    ("field_name", "replacement", "expected_reason"),
    [
        (
            "target_set_status",
            "blocked",
            "current_scope_invalid:target_set_not_ready",
        ),
        (
            "envelope_set_status",
            "blocked",
            "current_scope_invalid:envelope_set_not_prepared",
        ),
        (
            "envelopes",
            (),
            "current_scope_invalid:target_envelopes_missing",
        ),
    ],
)
def test_stale_or_changed_envelope_set_fails_closed(
    field_name: str,
    replacement: object,
    expected_reason: str,
) -> None:
    approved_scope = _scope()
    gate = _approved_gate(approved_scope)

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=replace(
            approved_scope,
            **{field_name: replacement},
        ),
    )

    assert result.valid is False
    assert expected_reason in result.reasons


@pytest.mark.parametrize("status", ["pending", "rejected", "expired"])
def test_non_approved_gate_fails_closed(status: str) -> None:
    scope = _scope()
    result = validate_autopilot_approval_digest(
        approval_gate=_approved_gate(scope, status=status),
        current_scope=scope,
    )

    assert result.valid is False
    assert "approval_gate_not_approved" in result.reasons


@pytest.mark.parametrize(
    ("resolved", "decided", "expected_reason"),
    [
        (False, True, "approval_gate_not_resolved"),
        (True, False, "approval_gate_decision_timestamp_missing"),
    ],
)
def test_unresolved_or_undated_gate_fails_closed(
    resolved: bool,
    decided: bool,
    expected_reason: str,
) -> None:
    scope = _scope()
    result = validate_autopilot_approval_digest(
        approval_gate=_approved_gate(
            scope,
            resolved=resolved,
            decided=decided,
        ),
        current_scope=scope,
    )

    assert result.valid is False
    assert expected_reason in result.reasons


def test_tampered_redacted_metadata_fails_even_when_digest_is_unchanged() -> None:
    scope = _scope()
    digest = build_autopilot_approval_digest(scope)
    original_nested = digest.gate_metadata[
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
    ]
    tampered = {
        "kind": "autopilot_target_envelope_review",
        "unrelated_existing_evidence": {"preserved": True},
        **digest.gate_metadata,
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY: {
            **original_nested,
            "envelope_summaries": [
                {
                    **original_nested["envelope_summaries"][0],
                    "dealer_id": 999,
                }
            ],
        },
    }

    result = validate_autopilot_approval_digest(
        approval_gate=_approved_gate(scope, metadata=tampered),
        current_scope=scope,
    )

    assert result.valid is False
    assert "approval_digest_metadata_mismatch" in result.reasons
    assert "approval_digest_mismatch" not in result.reasons


def test_nested_digest_validation_preserves_unrelated_gate_metadata() -> None:
    scope = _scope()
    digest = build_autopilot_approval_digest(scope)
    metadata = {
        "kind": "autopilot_target_envelope_review",
        "envelope_set_id": scope.envelope_set_id,
        "target_set_id": scope.target_set_id,
        "existing_review_summary": {"approved_targets": 1},
        **digest.gate_metadata,
    }
    gate = _approved_gate(scope, metadata=metadata)

    result = validate_autopilot_approval_digest(
        approval_gate=gate,
        current_scope=scope,
    )

    assert result.valid is True
    assert gate.metadata_json["kind"] == "autopilot_target_envelope_review"
    assert gate.metadata_json["existing_review_summary"] == {
        "approved_targets": 1
    }


def test_persisted_digest_record_is_required_and_fully_bound() -> None:
    scope = _scope()
    gate = _approved_gate(scope)
    values = autopilot_approval_digest_record_values(
        approval_gate=gate,
        scope=scope,
    )
    record = SimpleNamespace(**values)

    valid = validate_persisted_autopilot_approval_digest(
        approval_gate=gate,
        approval_digest_record=record,
        current_scope=scope,
    )
    missing = validate_persisted_autopilot_approval_digest(
        approval_gate=gate,
        approval_digest_record=None,
        current_scope=scope,
    )

    assert valid.valid is True
    assert values["approval_gate_id"] == gate.id
    assert len(values["approval_digest"]) == 64
    assert missing.valid is False
    assert "approval_digest_record_missing" in missing.reasons


@pytest.mark.parametrize(
    ("field_name", "replacement", "reason"),
    [
        ("approval_gate_id", 72, "approval_digest_record_gate_mismatch"),
        ("buyer_id", 12, "approval_digest_record_buyer_mismatch"),
        (
            "vehicle_request_id",
            22,
            "approval_digest_record_vehicle_request_mismatch",
        ),
        ("outreach_run_id", 42, "approval_digest_record_run_mismatch"),
        (
            "approval_digest",
            "f" * 64,
            "approval_digest_record_mismatch",
        ),
        (
            "digest_algorithm",
            "sha512",
            "approval_digest_record_algorithm_mismatch",
        ),
        (
            "schema_version",
            "v2",
            "approval_digest_record_schema_mismatch",
        ),
        (
            "approved_at",
            datetime(2026, 7, 30, tzinfo=timezone.utc),
            "approval_digest_record_approved_at_mismatch",
        ),
    ],
)
def test_persisted_digest_record_mutations_fail_closed(
    field_name: str,
    replacement: object,
    reason: str,
) -> None:
    scope = _scope()
    gate = _approved_gate(scope)
    values = autopilot_approval_digest_record_values(
        approval_gate=gate,
        scope=scope,
    )
    values[field_name] = replacement

    result = validate_persisted_autopilot_approval_digest(
        approval_gate=gate,
        approval_digest_record=SimpleNamespace(**values),
        current_scope=scope,
    )

    assert result.valid is False
    assert reason in result.reasons


def test_record_helpers_enforce_alignment_and_build_valid_scope() -> None:
    policy = {
        "allowed": True,
        "policy_version": POLICY_VERSION,
        "policy_checked_template_id": "autopilot-kickoff",
        "policy_checked_template_version": "v3",
        "policy_checked_draft_fingerprint": "sha256:draft-501",
    }
    envelope_record = SimpleNamespace(
        id=501,
        target_id=401,
        dealer_id=301,
        channel="email",
        subject_preview=SUBJECT,
        body_preview=BODY,
        template_id="autopilot-kickoff",
        template_version="v3",
        draft_fingerprint="sha256:draft-501",
        policy_decision_json=policy,
        status="prepared",
    )
    target_record = SimpleNamespace(
        id=401,
        dealer_id=301,
        contact_point_id=201,
        channel="email",
        status="included",
        recommended_order=1,
    )
    activation = SimpleNamespace(id=31, buyer_id=11, vehicle_request_id=21)
    run = SimpleNamespace(
        id=41,
        buyer_id=11,
        vehicle_request_id=21,
        activation_request_id=31,
    )
    target_set = SimpleNamespace(
        id=51,
        buyer_id=11,
        vehicle_request_id=21,
        activation_request_id=31,
        outreach_run_id=41,
        idempotency_key="target-set-idempotency-v1",
        status="ready",
    )
    envelope_set = SimpleNamespace(
        id=61,
        buyer_id=11,
        vehicle_request_id=21,
        activation_request_id=31,
        outreach_run_id=41,
        target_set_id=51,
        idempotency_key="envelope-set-idempotency-v1",
        status="prepared",
    )

    approval_envelope = approval_envelope_from_records(
        envelope=envelope_record,
        target=target_record,
        recipient_reference=RECIPIENT,
        final_disclosed_body=BODY,
    )
    scope = approval_scope_from_records(
        activation=activation,
        run=run,
        target_set=target_set,
        envelope_set=envelope_set,
        envelopes=(approval_envelope,),
        target_otd=31_500.0,
        walk_away_otd=33_000.0,
    )

    result = validate_autopilot_approval_digest(
        approval_gate=_approved_gate(scope),
        current_scope=scope,
    )
    assert result.valid is True
    assert result.reasons == ()


def test_record_helper_rejects_target_alignment_mismatch() -> None:
    envelope_record = SimpleNamespace(
        id=501,
        target_id=401,
        dealer_id=301,
        channel="email",
    )
    target_record = SimpleNamespace(
        id=999,
        dealer_id=301,
        contact_point_id=201,
        channel="email",
    )

    with pytest.raises(
        AutopilotApprovalDigestError,
        match="target_reference_mismatch",
    ):
        approval_envelope_from_records(
            envelope=envelope_record,
            target=target_record,
            recipient_reference=RECIPIENT,
            final_disclosed_body=BODY,
        )


def test_record_adapter_accepts_actual_target_and_envelope_model_shapes() -> None:
    target = AutopilotDealerTarget(
        id=401,
        target_set_id=51,
        dealer_id=301,
        dealer_name="Example Dealer",
        channel="email_draft_review",
        recommended_order=1,
        status="included",
        contact_point_id=201,
    )
    envelope = AutopilotTargetEnvelope(
        id=501,
        envelope_set_id=61,
        target_id=401,
        dealer_id=301,
        dealer_name="Example Dealer",
        channel="email_draft_review",
        status="prepared",
        subject_preview=SUBJECT,
        body_preview=BODY,
        template_id="autopilot-kickoff",
        template_version="v3",
        draft_fingerprint="sha256:draft-501",
        policy_decision_json={
            "allowed": True,
            "policy_version": POLICY_VERSION,
            "policy_checked_template_id": "autopilot-kickoff",
            "policy_checked_template_version": "v3",
            "policy_checked_draft_fingerprint": "sha256:draft-501",
        },
    )

    adapted = approval_envelope_from_records(
        envelope=envelope,
        target=target,
        recipient_reference=RECIPIENT,
        final_disclosed_body=BODY,
    )

    assert target.status == "included"
    assert envelope.status == "prepared"
    assert adapted.target_envelope_id == 501
    assert adapted.target_id == 401
    assert adapted.contact_point_id == 201
    assert adapted.status == "prepared"
    assert adapted.target_status == "included"
    assert adapted.recommended_order == 1
    assert adapted.channel == "email"
    assert adapted.policy_version == OUTBOUND_MESSAGE_POLICY_VERSION


def test_preview_channel_alias_binds_to_actual_dispatch_channel() -> None:
    preview = _envelope(channel="email_draft_review")
    actual = _envelope(channel="email")

    preview_digest = build_autopilot_approval_digest(
        _scope(envelopes=(preview,))
    )
    actual_digest = build_autopilot_approval_digest(
        _scope(envelopes=(actual,))
    )

    assert preview_digest.digest == actual_digest.digest
    assert preview_digest.canonical_payload["envelopes"][0]["channel"] == (
        "email"
    )
