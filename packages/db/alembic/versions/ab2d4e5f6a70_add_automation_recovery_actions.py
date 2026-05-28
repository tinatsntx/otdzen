"""Add automation recovery actions

Revision ID: ab2d4e5f6a70
Revises: e0a4b7c6d9f2
Create Date: 2026-05-28 22:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ab2d4e5f6a70"
down_revision: Union[str, Sequence[str], None] = "e0a4b7c6d9f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str], *, unique: bool = False) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "automation_recovery_actions" not in _existing_tables(inspector):
        op.create_table(
            "automation_recovery_actions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("idempotency_key", sa.String(), nullable=False),
            sa.Column("action_type", sa.String(), nullable=False),
            sa.Column("channel", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("conversation_id", sa.Integer(), nullable=True),
            sa.Column("dealer_id", sa.Integer(), nullable=True),
            sa.Column("message_id", sa.Integer(), nullable=True),
            sa.Column("requested_by_operator", sa.String(), nullable=True),
            sa.Column("dry_run", sa.Boolean(), nullable=True),
            sa.Column("reason", sa.String(), nullable=True),
            sa.Column("plan_json", sa.JSON(), nullable=True),
            sa.Column("result_json", sa.JSON(), nullable=True),
            sa.Column("policy_decision_json", sa.JSON(), nullable=True),
            sa.Column("audit_event_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("executed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["audit_event_id"], ["audit_events.id"]),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
            sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
            sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("idempotency_key", name="uq_automation_recovery_actions_idempotency_key"),
        )

    inspector = sa.inspect(bind)
    for column in (
        "id",
        "idempotency_key",
        "action_type",
        "channel",
        "status",
        "vehicle_request_id",
        "conversation_id",
        "dealer_id",
        "message_id",
        "requested_by_operator",
    ):
        _create_index_if_missing(
            inspector,
            "automation_recovery_actions",
            f"ix_automation_recovery_actions_{column}",
            [column],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "automation_recovery_actions" not in _existing_tables(inspector):
        return
    for column in (
        "requested_by_operator",
        "message_id",
        "dealer_id",
        "conversation_id",
        "vehicle_request_id",
        "status",
        "channel",
        "action_type",
        "idempotency_key",
        "id",
    ):
        index_name = f"ix_automation_recovery_actions_{column}"
        if index_name in _existing_indexes(inspector, "automation_recovery_actions"):
            op.drop_index(index_name, table_name="automation_recovery_actions")
    op.drop_table("automation_recovery_actions")
