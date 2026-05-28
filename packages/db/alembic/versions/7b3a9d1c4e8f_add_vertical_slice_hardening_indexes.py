"""Add vertical slice hardening indexes

Revision ID: 7b3a9d1c4e8f
Revises: 2f1e9b7c6d5a
Create Date: 2026-05-28 18:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7b3a9d1c4e8f"
down_revision: Union[str, Sequence[str], None] = "2f1e9b7c6d5a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    ("vehicle_requests", "ix_vehicle_requests_buyer_id", ["buyer_id"]),
    ("vehicle_requests", "ix_vehicle_requests_status", ["status"]),
    ("artifacts", "ix_artifacts_vehicle_request_id", ["vehicle_request_id"]),
    ("artifacts", "ix_artifacts_conversation_id", ["conversation_id"]),
    ("artifacts", "ix_artifacts_status", ["status"]),
    ("quotes", "ix_quotes_dealer_id", ["dealer_id"]),
    ("quotes", "ix_quotes_status", ["status"]),
    ("fee_lines", "ix_fee_lines_quote_id", ["quote_id"]),
    ("conversations", "ix_conversations_buyer_id", ["buyer_id"]),
    ("conversations", "ix_conversations_vehicle_request_id", ["vehicle_request_id"]),
    ("conversations", "ix_conversations_dealer_id", ["dealer_id"]),
    ("conversations", "ix_conversations_state", ["state"]),
    ("messages", "ix_messages_conversation_id", ["conversation_id"]),
    ("messages", "ix_messages_delivery_status", ["delivery_status"]),
    ("messages", "ix_messages_policy_status", ["policy_status"]),
    ("messages", "ix_messages_approval_gate_id", ["approval_gate_id"]),
    ("approval_gates", "ix_approval_gates_buyer_id", ["buyer_id"]),
    ("approval_gates", "ix_approval_gates_conversation_id", ["conversation_id"]),
    ("approval_gates", "ix_approval_gates_message_id", ["message_id"]),
    ("approval_gates", "ix_approval_gates_status", ["status"]),
    ("audit_events", "ix_audit_events_event_type", ["event_type"]),
    ("audit_events", "ix_audit_events_entity", ["entity_type", "entity_id"]),
)


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    return {index["name"] for index in inspector.get_indexes(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    for table_name, index_name, columns in INDEXES:
        if table_name not in tables:
            continue
        if index_name in _existing_indexes(inspector, table_name):
            continue
        op.create_index(index_name, table_name, columns, unique=False)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    for table_name, index_name, _columns in reversed(INDEXES):
        if table_name not in tables:
            continue
        if index_name not in _existing_indexes(inspector, table_name):
            continue
        op.drop_index(index_name, table_name=table_name)
        inspector = sa.inspect(bind)
