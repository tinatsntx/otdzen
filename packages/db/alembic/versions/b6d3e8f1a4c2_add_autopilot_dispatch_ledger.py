"""Add Autopilot approval, dispatch, suppression, and cap ledgers

Revision ID: b6d3e8f1a4c2
Revises: a7d4e9c2b6f1
Create Date: 2026-07-29 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6d3e8f1a4c2"
down_revision: Union[str, Sequence[str], None] = "a7d4e9c2b6f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _create_indexes(
    table_name: str,
    indexes: Sequence[tuple[str, Sequence[str], bool]],
) -> None:
    for index_name, columns, unique in indexes:
        op.create_index(
            index_name,
            table_name,
            list(columns),
            unique=unique,
        )


def _drop_indexes(table_name: str, index_names: Sequence[str]) -> None:
    for index_name in index_names:
        op.drop_index(index_name, table_name=table_name)


def upgrade() -> None:
    op.create_table(
        "autopilot_approval_digests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("outreach_run_id", sa.Integer(), nullable=False),
        sa.Column("approval_gate_id", sa.Integer(), nullable=False),
        sa.Column("approval_digest", sa.String(length=64), nullable=False),
        sa.Column("digest_algorithm", sa.String(), nullable=False),
        sa.Column("schema_version", sa.String(), nullable=False),
        sa.Column("approved_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "digest_algorithm = 'sha256' AND length(approval_digest) = 64",
            name="ck_autopilot_approval_digests_sha256",
        ),
        sa.ForeignKeyConstraint(["approval_gate_id"], ["approval_gates.id"]),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(
            ["outreach_run_id"],
            ["autopilot_outreach_runs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_request_id"],
            ["vehicle_requests.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "approval_gate_id",
            name="uq_autopilot_approval_digests_gate",
        ),
    )
    _create_indexes(
        "autopilot_approval_digests",
        (
            ("ix_autopilot_approval_digests_id", ("id",), False),
            (
                "ix_autopilot_approval_digests_buyer_id",
                ("buyer_id",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_vehicle_request_id",
                ("vehicle_request_id",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_outreach_run_id",
                ("outreach_run_id",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_approval_gate_id",
                ("approval_gate_id",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_approval_digest",
                ("approval_digest",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_approved_at",
                ("approved_at",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_created_at",
                ("created_at",),
                False,
            ),
            (
                "ix_autopilot_approval_digests_run_buyer",
                ("outreach_run_id", "buyer_id"),
                False,
            ),
        ),
    )

    op.create_table(
        "autopilot_dispatches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("outreach_run_id", sa.Integer(), nullable=False),
        sa.Column("target_envelope_id", sa.Integer(), nullable=False),
        sa.Column("approval_digest_id", sa.Integer(), nullable=False),
        sa.Column("approval_gate_id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("message_id", sa.Integer(), nullable=True),
        sa.Column("payment_source_type", sa.String(), nullable=False),
        sa.Column("activation_payment_id", sa.Integer(), nullable=True),
        sa.Column("purchase_id", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("claim_token_hash", sa.String(length=64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("disclosure_version", sa.String(), nullable=True),
        sa.Column("composed_payload_digest", sa.String(length=64), nullable=True),
        sa.Column("provider_name", sa.String(), nullable=True),
        sa.Column(
            "provider_message_id_hash",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column(
            "redacted_provider_receipt_json",
            sa.JSON(),
            nullable=False,
        ),
        sa.Column("blocked_reason_code", sa.String(), nullable=True),
        sa.Column("last_error_code", sa.String(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(), nullable=False),
        sa.Column("sending_at", sa.DateTime(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("blocked_at", sa.DateTime(), nullable=True),
        sa.Column("failed_at", sa.DateTime(), nullable=True),
        sa.Column("delivery_unknown_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_autopilot_dispatches_attempt_count",
        ),
        sa.CheckConstraint(
            "("
            "payment_source_type = 'autopilot_activation_payment' "
            "AND activation_payment_id IS NOT NULL AND purchase_id IS NULL"
            ") OR ("
            "payment_source_type = 'purchase' "
            "AND purchase_id IS NOT NULL AND activation_payment_id IS NULL"
            ")",
            name="ck_autopilot_dispatches_payment_source",
        ),
        sa.CheckConstraint(
            "status IN ('claimed', 'sending', 'sent', 'blocked', 'failed', "
            "'delivery_unknown')",
            name="ck_autopilot_dispatches_status",
        ),
        sa.ForeignKeyConstraint(
            ["activation_payment_id"],
            ["autopilot_activation_payments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["approval_digest_id"],
            ["autopilot_approval_digests.id"],
        ),
        sa.ForeignKeyConstraint(["approval_gate_id"], ["approval_gates.id"]),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.ForeignKeyConstraint(
            ["outreach_run_id"],
            ["autopilot_outreach_runs.id"],
        ),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"]),
        sa.ForeignKeyConstraint(
            ["target_envelope_id"],
            ["autopilot_target_envelopes.id"],
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_request_id"],
            ["vehicle_requests.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_autopilot_dispatches_idempotency_key",
        ),
        sa.UniqueConstraint(
            "outreach_run_id",
            "target_envelope_id",
            name="uq_autopilot_dispatches_run_envelope",
        ),
    )
    _create_indexes(
        "autopilot_dispatches",
        (
            ("ix_autopilot_dispatches_id", ("id",), False),
            ("ix_autopilot_dispatches_buyer_id", ("buyer_id",), False),
            (
                "ix_autopilot_dispatches_vehicle_request_id",
                ("vehicle_request_id",),
                False,
            ),
            (
                "ix_autopilot_dispatches_outreach_run_id",
                ("outreach_run_id",),
                False,
            ),
            (
                "ix_autopilot_dispatches_target_envelope_id",
                ("target_envelope_id",),
                False,
            ),
            (
                "ix_autopilot_dispatches_approval_digest_id",
                ("approval_digest_id",),
                False,
            ),
            (
                "ix_autopilot_dispatches_approval_gate_id",
                ("approval_gate_id",),
                False,
            ),
            ("ix_autopilot_dispatches_dealer_id", ("dealer_id",), False),
            (
                "ix_autopilot_dispatches_conversation_id",
                ("conversation_id",),
                False,
            ),
            ("ix_autopilot_dispatches_message_id", ("message_id",), False),
            (
                "ix_autopilot_dispatches_payment_source_type",
                ("payment_source_type",),
                False,
            ),
            (
                "ix_autopilot_dispatches_activation_payment_id",
                ("activation_payment_id",),
                False,
            ),
            ("ix_autopilot_dispatches_purchase_id", ("purchase_id",), False),
            ("ix_autopilot_dispatches_channel", ("channel",), False),
            ("ix_autopilot_dispatches_status", ("status",), False),
            (
                "ix_autopilot_dispatches_idempotency_key",
                ("idempotency_key",),
                False,
            ),
            (
                "ix_autopilot_dispatches_lease_expires_at",
                ("lease_expires_at",),
                False,
            ),
            (
                "ix_autopilot_dispatches_disclosure_version",
                ("disclosure_version",),
                False,
            ),
            (
                "ix_autopilot_dispatches_provider_name",
                ("provider_name",),
                False,
            ),
            (
                "ix_autopilot_dispatches_blocked_reason_code",
                ("blocked_reason_code",),
                False,
            ),
            (
                "ix_autopilot_dispatches_last_error_code",
                ("last_error_code",),
                False,
            ),
            ("ix_autopilot_dispatches_claimed_at", ("claimed_at",), False),
            ("ix_autopilot_dispatches_sent_at", ("sent_at",), False),
            ("ix_autopilot_dispatches_created_at", ("created_at",), False),
            (
                "ix_autopilot_dispatches_run_status",
                ("outreach_run_id", "status"),
                False,
            ),
            (
                "ix_autopilot_dispatches_buyer_request",
                ("buyer_id", "vehicle_request_id"),
                False,
            ),
            (
                "ix_autopilot_dispatches_dealer_status",
                ("dealer_id", "status"),
                False,
            ),
            (
                "ix_autopilot_dispatches_approval_digest",
                ("approval_digest_id", "target_envelope_id"),
                False,
            ),
        ),
    )

    op.create_table(
        "dealer_suppressions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("suppression_key", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=True),
        sa.Column("dealer_id", sa.Integer(), nullable=True),
        sa.Column("contact_hash", sa.String(length=64), nullable=True),
        sa.Column("hash_algorithm", sa.String(), nullable=True),
        sa.Column("channel", sa.String(), nullable=True),
        sa.Column("reason_code", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("redacted_evidence_json", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "contact_hash IS NULL OR "
            "(hash_algorithm = 'sha256' AND length(contact_hash) = 64)",
            name="ck_dealer_suppressions_contact_hash",
        ),
        sa.CheckConstraint(
            "(scope = 'global' AND buyer_id IS NULL) "
            "OR (scope = 'buyer' AND buyer_id IS NOT NULL)",
            name="ck_dealer_suppressions_scope",
        ),
        sa.CheckConstraint(
            "dealer_id IS NOT NULL OR contact_hash IS NOT NULL",
            name="ck_dealer_suppressions_target",
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "suppression_key",
            name="uq_dealer_suppressions_suppression_key",
        ),
    )
    _create_indexes(
        "dealer_suppressions",
        (
            ("ix_dealer_suppressions_id", ("id",), False),
            (
                "ix_dealer_suppressions_suppression_key",
                ("suppression_key",),
                False,
            ),
            ("ix_dealer_suppressions_scope", ("scope",), False),
            ("ix_dealer_suppressions_buyer_id", ("buyer_id",), False),
            ("ix_dealer_suppressions_dealer_id", ("dealer_id",), False),
            ("ix_dealer_suppressions_contact_hash", ("contact_hash",), False),
            ("ix_dealer_suppressions_channel", ("channel",), False),
            ("ix_dealer_suppressions_reason_code", ("reason_code",), False),
            ("ix_dealer_suppressions_source", ("source",), False),
            ("ix_dealer_suppressions_active", ("active",), False),
            ("ix_dealer_suppressions_starts_at", ("starts_at",), False),
            ("ix_dealer_suppressions_expires_at", ("expires_at",), False),
            ("ix_dealer_suppressions_created_at", ("created_at",), False),
            (
                "ix_dealer_suppressions_dealer_lookup",
                ("dealer_id", "scope", "buyer_id", "channel", "active"),
                False,
            ),
            (
                "ix_dealer_suppressions_contact_lookup",
                ("contact_hash", "scope", "buyer_id", "channel", "active"),
                False,
            ),
        ),
    )

    op.create_table(
        "autopilot_dispatch_cap_buckets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bucket_date", sa.Date(), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("bucket_key", sa.String(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=True),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
        sa.Column("limit_value", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "limit_value > 0",
            name="ck_autopilot_dispatch_cap_buckets_limit",
        ),
        sa.CheckConstraint(
            "scope IN ('dealer', 'request', 'global')",
            name="ck_autopilot_dispatch_cap_buckets_scope",
        ),
        sa.CheckConstraint(
            "("
            "scope = 'dealer' AND dealer_id IS NOT NULL "
            "AND vehicle_request_id IS NULL"
            ") OR ("
            "scope = 'request' AND vehicle_request_id IS NOT NULL "
            "AND dealer_id IS NULL"
            ") OR ("
            "scope = 'global' AND dealer_id IS NULL "
            "AND vehicle_request_id IS NULL AND bucket_key = 'global'"
            ")",
            name="ck_autopilot_dispatch_cap_buckets_target",
        ),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.ForeignKeyConstraint(
            ["vehicle_request_id"],
            ["vehicle_requests.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "bucket_date",
            "scope",
            "bucket_key",
            name="uq_autopilot_dispatch_cap_buckets_day_scope",
        ),
    )
    _create_indexes(
        "autopilot_dispatch_cap_buckets",
        (
            ("ix_autopilot_dispatch_cap_buckets_id", ("id",), False),
            (
                "ix_autopilot_dispatch_cap_buckets_bucket_date",
                ("bucket_date",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_buckets_scope",
                ("scope",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_buckets_dealer_id",
                ("dealer_id",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_buckets_vehicle_request_id",
                ("vehicle_request_id",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_buckets_created_at",
                ("created_at",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_buckets_lookup",
                ("bucket_date", "scope", "bucket_key"),
                False,
            ),
        ),
    )

    op.create_table(
        "autopilot_dispatch_cap_reservations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dispatch_id", sa.Integer(), nullable=False),
        sa.Column("cap_bucket_id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("slot_number", sa.Integer(), nullable=False),
        sa.Column("reserved_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "scope IN ('dealer', 'request', 'global')",
            name="ck_autopilot_dispatch_cap_reservations_scope",
        ),
        sa.CheckConstraint(
            "slot_number > 0",
            name="ck_autopilot_dispatch_cap_reservations_slot",
        ),
        sa.ForeignKeyConstraint(
            ["cap_bucket_id"],
            ["autopilot_dispatch_cap_buckets.id"],
        ),
        sa.ForeignKeyConstraint(
            ["dispatch_id"],
            ["autopilot_dispatches.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "cap_bucket_id",
            "slot_number",
            name="uq_autopilot_dispatch_cap_reservations_bucket_slot",
        ),
        sa.UniqueConstraint(
            "dispatch_id",
            "scope",
            name="uq_autopilot_dispatch_cap_reservations_dispatch_scope",
        ),
    )
    _create_indexes(
        "autopilot_dispatch_cap_reservations",
        (
            (
                "ix_autopilot_dispatch_cap_reservations_id",
                ("id",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_reservations_dispatch_id",
                ("dispatch_id",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_reservations_cap_bucket_id",
                ("cap_bucket_id",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_reservations_scope",
                ("scope",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_reservations_reserved_at",
                ("reserved_at",),
                False,
            ),
            (
                "ix_autopilot_dispatch_cap_reservations_bucket",
                ("cap_bucket_id", "reserved_at"),
                False,
            ),
        ),
    )


def downgrade() -> None:
    _drop_indexes(
        "autopilot_dispatch_cap_reservations",
        (
            "ix_autopilot_dispatch_cap_reservations_bucket",
            "ix_autopilot_dispatch_cap_reservations_reserved_at",
            "ix_autopilot_dispatch_cap_reservations_scope",
            "ix_autopilot_dispatch_cap_reservations_cap_bucket_id",
            "ix_autopilot_dispatch_cap_reservations_dispatch_id",
            "ix_autopilot_dispatch_cap_reservations_id",
        ),
    )
    op.drop_table("autopilot_dispatch_cap_reservations")

    _drop_indexes(
        "autopilot_dispatch_cap_buckets",
        (
            "ix_autopilot_dispatch_cap_buckets_lookup",
            "ix_autopilot_dispatch_cap_buckets_created_at",
            "ix_autopilot_dispatch_cap_buckets_vehicle_request_id",
            "ix_autopilot_dispatch_cap_buckets_dealer_id",
            "ix_autopilot_dispatch_cap_buckets_scope",
            "ix_autopilot_dispatch_cap_buckets_bucket_date",
            "ix_autopilot_dispatch_cap_buckets_id",
        ),
    )
    op.drop_table("autopilot_dispatch_cap_buckets")

    _drop_indexes(
        "dealer_suppressions",
        (
            "ix_dealer_suppressions_contact_lookup",
            "ix_dealer_suppressions_dealer_lookup",
            "ix_dealer_suppressions_created_at",
            "ix_dealer_suppressions_expires_at",
            "ix_dealer_suppressions_starts_at",
            "ix_dealer_suppressions_active",
            "ix_dealer_suppressions_source",
            "ix_dealer_suppressions_reason_code",
            "ix_dealer_suppressions_channel",
            "ix_dealer_suppressions_contact_hash",
            "ix_dealer_suppressions_dealer_id",
            "ix_dealer_suppressions_buyer_id",
            "ix_dealer_suppressions_scope",
            "ix_dealer_suppressions_suppression_key",
            "ix_dealer_suppressions_id",
        ),
    )
    op.drop_table("dealer_suppressions")

    _drop_indexes(
        "autopilot_dispatches",
        (
            "ix_autopilot_dispatches_approval_digest",
            "ix_autopilot_dispatches_dealer_status",
            "ix_autopilot_dispatches_buyer_request",
            "ix_autopilot_dispatches_run_status",
            "ix_autopilot_dispatches_created_at",
            "ix_autopilot_dispatches_sent_at",
            "ix_autopilot_dispatches_claimed_at",
            "ix_autopilot_dispatches_last_error_code",
            "ix_autopilot_dispatches_blocked_reason_code",
            "ix_autopilot_dispatches_provider_name",
            "ix_autopilot_dispatches_disclosure_version",
            "ix_autopilot_dispatches_lease_expires_at",
            "ix_autopilot_dispatches_idempotency_key",
            "ix_autopilot_dispatches_status",
            "ix_autopilot_dispatches_channel",
            "ix_autopilot_dispatches_purchase_id",
            "ix_autopilot_dispatches_activation_payment_id",
            "ix_autopilot_dispatches_payment_source_type",
            "ix_autopilot_dispatches_message_id",
            "ix_autopilot_dispatches_conversation_id",
            "ix_autopilot_dispatches_dealer_id",
            "ix_autopilot_dispatches_approval_gate_id",
            "ix_autopilot_dispatches_approval_digest_id",
            "ix_autopilot_dispatches_target_envelope_id",
            "ix_autopilot_dispatches_outreach_run_id",
            "ix_autopilot_dispatches_vehicle_request_id",
            "ix_autopilot_dispatches_buyer_id",
            "ix_autopilot_dispatches_id",
        ),
    )
    op.drop_table("autopilot_dispatches")

    _drop_indexes(
        "autopilot_approval_digests",
        (
            "ix_autopilot_approval_digests_run_buyer",
            "ix_autopilot_approval_digests_created_at",
            "ix_autopilot_approval_digests_approved_at",
            "ix_autopilot_approval_digests_approval_digest",
            "ix_autopilot_approval_digests_approval_gate_id",
            "ix_autopilot_approval_digests_outreach_run_id",
            "ix_autopilot_approval_digests_vehicle_request_id",
            "ix_autopilot_approval_digests_buyer_id",
            "ix_autopilot_approval_digests_id",
        ),
    )
    op.drop_table("autopilot_approval_digests")
