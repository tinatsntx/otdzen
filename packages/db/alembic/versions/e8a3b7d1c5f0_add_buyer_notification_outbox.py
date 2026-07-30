"""Add buyer notification preferences and delivery outbox

Revision ID: e8a3b7d1c5f0
Revises: d7f2a9c4e6b1
Create Date: 2026-07-30 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e8a3b7d1c5f0"
down_revision: Union[str, Sequence[str], None] = "d7f2a9c4e6b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "buyer_notification_preferences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column(
            "email_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "new_quote_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "pending_approval_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "run_completion_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "unsubscribe_token_version",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
        sa.Column("unsubscribed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "unsubscribe_token_version > 0",
            name="ck_buyer_notification_preferences_token_version",
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "buyer_id",
            name="uq_buyer_notification_preferences_buyer_id",
        ),
    )
    op.create_index(
        "ix_buyer_notification_preferences_id",
        "buyer_notification_preferences",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_buyer_notification_preferences_buyer_id",
        "buyer_notification_preferences",
        ["buyer_id"],
        unique=True,
    )

    op.create_table(
        "buyer_notification_deliveries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("notification_type", sa.String(), nullable=False),
        sa.Column("source_entity_type", sa.String(), nullable=False),
        sa.Column("source_entity_id", sa.String(), nullable=False),
        sa.Column(
            "status",
            sa.String(),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("skipped_at", sa.DateTime(), nullable=True),
        sa.Column("provider", sa.String(), nullable=True),
        sa.Column("provider_message_id_sha256", sa.String(64), nullable=True),
        sa.Column("template_name", sa.String(), nullable=True),
        sa.Column("template_version", sa.String(), nullable=True),
        sa.Column("failure_code", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_buyer_notification_deliveries_attempt_count",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'skipped', 'failed')",
            name="ck_buyer_notification_deliveries_status",
        ),
        sa.CheckConstraint(
            "notification_type IN "
            "('new_quote', 'pending_approval', 'run_completion')",
            name="ck_buyer_notification_deliveries_type",
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "buyer_id",
            "notification_type",
            "source_entity_type",
            "source_entity_id",
            name="uq_buyer_notification_deliveries_source",
        ),
    )
    for index_name, columns in (
        ("ix_buyer_notification_deliveries_id", ["id"]),
        ("ix_buyer_notification_deliveries_buyer_id", ["buyer_id"]),
        (
            "ix_buyer_notification_deliveries_notification_type",
            ["notification_type"],
        ),
        (
            "ix_buyer_notification_deliveries_source_entity_type",
            ["source_entity_type"],
        ),
        (
            "ix_buyer_notification_deliveries_source_entity_id",
            ["source_entity_id"],
        ),
        ("ix_buyer_notification_deliveries_status", ["status"]),
        (
            "ix_buyer_notification_deliveries_next_attempt_at",
            ["next_attempt_at"],
        ),
        (
            "ix_buyer_notification_deliveries_created_at",
            ["created_at"],
        ),
        (
            "ix_buyer_notification_deliveries_due",
            ["status", "next_attempt_at"],
        ),
    ):
        op.create_index(
            index_name,
            "buyer_notification_deliveries",
            columns,
            unique=False,
        )


def downgrade() -> None:
    op.drop_table("buyer_notification_deliveries")
    op.drop_table("buyer_notification_preferences")
