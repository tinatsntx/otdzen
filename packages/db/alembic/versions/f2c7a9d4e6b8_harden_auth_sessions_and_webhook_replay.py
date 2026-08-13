"""Harden auth sessions and authenticated webhook replay controls

Revision ID: f2c7a9d4e6b8
Revises: e8a3b7d1c5f0
Create Date: 2026-08-11 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2c7a9d4e6b8"
down_revision: Union[str, Sequence[str], None] = "e8a3b7d1c5f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "buyers",
        sa.Column("session_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "operator_users",
        sa.Column("session_version", sa.Integer(), nullable=False, server_default="1"),
    )

    op.create_table(
        "voice_relay_nonces",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("attempt_id", sa.Integer(), nullable=True),
        sa.Column("call_sid", sa.String(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["attempt_id"], ["voice_call_attempts.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_voice_relay_nonces_token_hash"),
    )
    for index_name, columns, unique in (
        ("ix_voice_relay_nonces_id", ["id"], False),
        ("ix_voice_relay_nonces_token_hash", ["token_hash"], False),
        ("ix_voice_relay_nonces_attempt_id", ["attempt_id"], False),
        ("ix_voice_relay_nonces_call_sid", ["call_sid"], False),
        ("ix_voice_relay_nonces_expires_at", ["expires_at"], False),
        ("ix_voice_relay_nonces_consumed_at", ["consumed_at"], False),
    ):
        op.create_index(index_name, "voice_relay_nonces", columns, unique=unique)

    op.create_table(
        "authenticated_webhook_receipts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("provider_timestamp", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "request_digest",
            name="uq_authenticated_webhook_receipts_provider_digest",
        ),
    )
    for index_name, columns in (
        ("ix_authenticated_webhook_receipts_id", ["id"]),
        ("ix_authenticated_webhook_receipts_provider", ["provider"]),
        ("ix_authenticated_webhook_receipts_created_at", ["created_at"]),
    ):
        op.create_index(
            index_name,
            "authenticated_webhook_receipts",
            columns,
            unique=False,
        )


def downgrade() -> None:
    op.drop_table("authenticated_webhook_receipts")
    op.drop_table("voice_relay_nonces")
    op.drop_column("operator_users", "session_version")
    op.drop_column("buyers", "session_version")
