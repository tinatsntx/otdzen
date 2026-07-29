"""Add durable Autopilot negotiation touch lifecycle

Revision ID: c6e4f8a2d9b0
Revises: b6d3e8f1a4c2
Create Date: 2026-07-29 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c6e4f8a2d9b0"
down_revision: Union[str, Sequence[str], None] = "b6d3e8f1a4c2"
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
    with op.batch_alter_table("autopilot_outreach_runs") as batch_op:
        batch_op.add_column(
            sa.Column(
                "negotiation_status",
                sa.String(),
                nullable=False,
                server_default="not_started",
            )
        )
        batch_op.add_column(
            sa.Column("negotiation_started_at", sa.DateTime(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("negotiation_completed_at", sa.DateTime(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("next_action_at", sa.DateTime(), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_autopilot_outreach_runs_negotiation_status",
            "negotiation_status IN ('not_started', 'active', "
            "'awaiting_buyer', 'completed', 'failed', 'cancelled')",
        )
        batch_op.create_index(
            "ix_autopilot_outreach_runs_negotiation_status",
            ["negotiation_status"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_outreach_runs_negotiation_started_at",
            ["negotiation_started_at"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_outreach_runs_negotiation_completed_at",
            ["negotiation_completed_at"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_outreach_runs_next_action_at",
            ["next_action_at"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_outreach_runs_negotiation_due",
            ["negotiation_status", "next_action_at"],
            unique=False,
        )

    op.create_table(
        "autopilot_negotiation_touches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("outreach_run_id", sa.Integer(), nullable=False),
        sa.Column("target_envelope_id", sa.Integer(), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("approval_digest_id", sa.Integer(), nullable=False),
        sa.Column("source_message_id", sa.Integer(), nullable=True),
        sa.Column("source_quote_id", sa.Integer(), nullable=True),
        sa.Column("approval_gate_id", sa.Integer(), nullable=True),
        sa.Column("message_id", sa.Integer(), nullable=True),
        sa.Column("touch_kind", sa.String(), nullable=False),
        sa.Column("touch_sequence", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(),
            nullable=False,
            server_default="scheduled",
        ),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("claim_token_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "composed_payload_digest",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column(
            "policy_decision_json",
            sa.JSON(),
            nullable=False,
        ),
        sa.Column(
            "decision_summary_json",
            sa.JSON(),
            nullable=False,
        ),
        sa.Column("terminal_reason_code", sa.String(), nullable=True),
        sa.Column("last_error_code", sa.String(), nullable=True),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("scheduled_at", sa.DateTime(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("drafted_at", sa.DateTime(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("skipped_at", sa.DateTime(), nullable=True),
        sa.Column("blocked_at", sa.DateTime(), nullable=True),
        sa.Column("failed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_autopilot_negotiation_touches_attempt_count",
        ),
        sa.CheckConstraint(
            "claim_token_hash IS NULL OR length(claim_token_hash) = 64",
            name="ck_autopilot_negotiation_touches_claim_hash",
        ),
        sa.CheckConstraint(
            "touch_kind IN ('follow_up', 'tag_reply', 'clarification', "
            "'counter', 'hold_notice')",
            name="ck_autopilot_negotiation_touches_kind",
        ),
        sa.CheckConstraint(
            "composed_payload_digest IS NULL OR "
            "length(composed_payload_digest) = 64",
            name="ck_autopilot_negotiation_touches_payload_digest",
        ),
        sa.CheckConstraint(
            "touch_sequence > 0",
            name="ck_autopilot_negotiation_touches_sequence",
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'claimed', 'drafted', "
            "'approval_required', 'sent', 'skipped', 'blocked', 'failed')",
            name="ck_autopilot_negotiation_touches_status",
        ),
        sa.ForeignKeyConstraint(["approval_digest_id"], ["autopilot_approval_digests.id"]),
        sa.ForeignKeyConstraint(["approval_gate_id"], ["approval_gates.id"]),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.ForeignKeyConstraint(["outreach_run_id"], ["autopilot_outreach_runs.id"]),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"]),
        sa.ForeignKeyConstraint(["source_quote_id"], ["quotes.id"]),
        sa.ForeignKeyConstraint(["target_envelope_id"], ["autopilot_target_envelopes.id"]),
        sa.ForeignKeyConstraint(["target_id"], ["autopilot_dealer_targets.id"]),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_autopilot_negotiation_touches_idempotency_key",
        ),
        sa.UniqueConstraint(
            "outreach_run_id",
            "target_envelope_id",
            "touch_sequence",
            name="uq_autopilot_negotiation_touches_run_envelope_sequence",
        ),
    )
    _create_indexes(
        "autopilot_negotiation_touches",
        (
            ("ix_autopilot_negotiation_touches_id", ("id",), False),
            (
                "ix_autopilot_negotiation_touches_buyer_id",
                ("buyer_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_vehicle_request_id",
                ("vehicle_request_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_outreach_run_id",
                ("outreach_run_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_target_envelope_id",
                ("target_envelope_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_target_id",
                ("target_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_dealer_id",
                ("dealer_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_conversation_id",
                ("conversation_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_approval_digest_id",
                ("approval_digest_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_source_message_id",
                ("source_message_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_source_quote_id",
                ("source_quote_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_approval_gate_id",
                ("approval_gate_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_message_id",
                ("message_id",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_touch_kind",
                ("touch_kind",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_status",
                ("status",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_idempotency_key",
                ("idempotency_key",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_due_at",
                ("due_at",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_lease_expires_at",
                ("lease_expires_at",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_terminal_reason_code",
                ("terminal_reason_code",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_last_error_code",
                ("last_error_code",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_scheduled_at",
                ("scheduled_at",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_sent_at",
                ("sent_at",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_created_at",
                ("created_at",),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_run_status_due",
                ("outreach_run_id", "status", "due_at"),
                False,
            ),
            (
                "ix_autopilot_negotiation_touches_conversation_status",
                ("conversation_id", "status"),
                False,
            ),
        ),
    )

    with op.batch_alter_table("autopilot_dispatches") as batch_op:
        batch_op.add_column(
            sa.Column("negotiation_touch_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("source_message_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("source_quote_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("proposed_otd", sa.Float(), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "touch_kind",
                sa.String(),
                nullable=False,
                server_default="kickoff",
            )
        )
        batch_op.add_column(
            sa.Column(
                "touch_sequence",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.create_foreign_key(
            "fk_autopilot_dispatches_negotiation_touch_id",
            "autopilot_negotiation_touches",
            ["negotiation_touch_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_autopilot_dispatches_source_message_id",
            "messages",
            ["source_message_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_autopilot_dispatches_source_quote_id",
            "quotes",
            ["source_quote_id"],
            ["id"],
        )
        batch_op.drop_constraint(
            "uq_autopilot_dispatches_run_envelope",
            type_="unique",
        )
        batch_op.create_unique_constraint(
            "uq_autopilot_dispatches_run_envelope_sequence",
            ["outreach_run_id", "target_envelope_id", "touch_sequence"],
        )
        batch_op.create_unique_constraint(
            "uq_autopilot_dispatches_negotiation_touch",
            ["negotiation_touch_id"],
        )
        batch_op.create_check_constraint(
            "ck_autopilot_dispatches_touch_sequence",
            "touch_sequence >= 0",
        )
        batch_op.create_check_constraint(
            "ck_autopilot_dispatches_touch_kind",
            "touch_kind IN ('kickoff', 'follow_up', 'tag_reply', "
            "'clarification', 'counter', 'hold_notice')",
        )
        batch_op.create_index(
            "ix_autopilot_dispatches_negotiation_touch_id",
            ["negotiation_touch_id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_dispatches_source_message_id",
            ["source_message_id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_dispatches_source_quote_id",
            ["source_quote_id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_autopilot_dispatches_touch_kind",
            ["touch_kind"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("autopilot_dispatches") as batch_op:
        batch_op.drop_index("ix_autopilot_dispatches_touch_kind")
        batch_op.drop_index("ix_autopilot_dispatches_source_quote_id")
        batch_op.drop_index("ix_autopilot_dispatches_source_message_id")
        batch_op.drop_index("ix_autopilot_dispatches_negotiation_touch_id")
        batch_op.drop_constraint(
            "ck_autopilot_dispatches_touch_kind",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_autopilot_dispatches_touch_sequence",
            type_="check",
        )
        batch_op.drop_constraint(
            "uq_autopilot_dispatches_negotiation_touch",
            type_="unique",
        )
        batch_op.drop_constraint(
            "uq_autopilot_dispatches_run_envelope_sequence",
            type_="unique",
        )
        batch_op.create_unique_constraint(
            "uq_autopilot_dispatches_run_envelope",
            ["outreach_run_id", "target_envelope_id"],
        )
        batch_op.drop_constraint(
            "fk_autopilot_dispatches_negotiation_touch_id",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "fk_autopilot_dispatches_source_quote_id",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "fk_autopilot_dispatches_source_message_id",
            type_="foreignkey",
        )
        batch_op.drop_column("touch_sequence")
        batch_op.drop_column("touch_kind")
        batch_op.drop_column("proposed_otd")
        batch_op.drop_column("source_quote_id")
        batch_op.drop_column("source_message_id")
        batch_op.drop_column("negotiation_touch_id")

    _drop_indexes(
        "autopilot_negotiation_touches",
        (
            "ix_autopilot_negotiation_touches_conversation_status",
            "ix_autopilot_negotiation_touches_run_status_due",
            "ix_autopilot_negotiation_touches_created_at",
            "ix_autopilot_negotiation_touches_sent_at",
            "ix_autopilot_negotiation_touches_scheduled_at",
            "ix_autopilot_negotiation_touches_last_error_code",
            "ix_autopilot_negotiation_touches_terminal_reason_code",
            "ix_autopilot_negotiation_touches_lease_expires_at",
            "ix_autopilot_negotiation_touches_due_at",
            "ix_autopilot_negotiation_touches_idempotency_key",
            "ix_autopilot_negotiation_touches_status",
            "ix_autopilot_negotiation_touches_touch_kind",
            "ix_autopilot_negotiation_touches_message_id",
            "ix_autopilot_negotiation_touches_approval_gate_id",
            "ix_autopilot_negotiation_touches_source_quote_id",
            "ix_autopilot_negotiation_touches_source_message_id",
            "ix_autopilot_negotiation_touches_approval_digest_id",
            "ix_autopilot_negotiation_touches_conversation_id",
            "ix_autopilot_negotiation_touches_dealer_id",
            "ix_autopilot_negotiation_touches_target_id",
            "ix_autopilot_negotiation_touches_target_envelope_id",
            "ix_autopilot_negotiation_touches_outreach_run_id",
            "ix_autopilot_negotiation_touches_vehicle_request_id",
            "ix_autopilot_negotiation_touches_buyer_id",
            "ix_autopilot_negotiation_touches_id",
        ),
    )
    op.drop_table("autopilot_negotiation_touches")

    with op.batch_alter_table("autopilot_outreach_runs") as batch_op:
        batch_op.drop_index(
            "ix_autopilot_outreach_runs_negotiation_due"
        )
        batch_op.drop_index(
            "ix_autopilot_outreach_runs_next_action_at"
        )
        batch_op.drop_index(
            "ix_autopilot_outreach_runs_negotiation_completed_at"
        )
        batch_op.drop_index(
            "ix_autopilot_outreach_runs_negotiation_started_at"
        )
        batch_op.drop_index(
            "ix_autopilot_outreach_runs_negotiation_status"
        )
        batch_op.drop_constraint(
            "ck_autopilot_outreach_runs_negotiation_status",
            type_="check",
        )
        batch_op.drop_column("next_action_at")
        batch_op.drop_column("negotiation_completed_at")
        batch_op.drop_column("negotiation_started_at")
        batch_op.drop_column("negotiation_status")
