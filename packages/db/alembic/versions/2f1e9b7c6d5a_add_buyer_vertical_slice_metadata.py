"""Add buyer vertical slice metadata

Revision ID: 2f1e9b7c6d5a
Revises: f81b0c4a2d6e
Create Date: 2026-05-28 15:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2f1e9b7c6d5a"
down_revision: Union[str, Sequence[str], None] = "f81b0c4a2d6e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    if table_name not in set(inspector.get_table_names()):
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in set(inspector.get_table_names()):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _add_enum_values(bind) -> None:
    if bind.dialect.name != "postgresql":
        return

    enum_values = {
        "actortype": ("POLICY", "PARSER", "OIDC", "EMAIL_ADAPTER"),
        "financemode": ("UNDECIDED",),
        "conversationstate": ("DRAFT", "ACTIVE", "PAUSED"),
        "quotestatus": ("PARSED", "NEEDS_CLARIFICATION", "REJECTED"),
        "gatetype": ("TITLE_REGISTRATION", "UNSUPPORTED_SAVINGS_CLAIM", "OUTBOUND_MESSAGE", "OTHER"),
    }
    for enum_name, values in enum_values.items():
        for value in values:
            op.execute(f"ALTER TYPE {enum_name} ADD VALUE IF NOT EXISTS '{value}'")


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str]) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns, unique=False)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    _add_enum_values(bind)

    dealer_columns = _existing_columns(inspector, "dealers")
    if dealer_columns:
        with op.batch_alter_table("dealers") as batch_op:
            if "created_at" not in dealer_columns:
                batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))
            if "updated_at" not in dealer_columns:
                batch_op.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))

    artifact_columns = _existing_columns(inspector, "artifacts")
    if artifact_columns:
        with op.batch_alter_table("artifacts") as batch_op:
            if "buyer_id" not in artifact_columns:
                batch_op.add_column(sa.Column("buyer_id", sa.Integer(), nullable=True))
            if "storage_key" not in artifact_columns:
                batch_op.add_column(sa.Column("storage_key", sa.String(), nullable=True))
            if "artifact_type" not in artifact_columns:
                batch_op.add_column(sa.Column("artifact_type", sa.String(), nullable=True))
            if "status" not in artifact_columns:
                batch_op.add_column(sa.Column("status", sa.String(), nullable=False, server_default="uploaded"))
        inspector = sa.inspect(bind)
        _create_index_if_missing(inspector, "artifacts", "ix_artifacts_buyer_id", ["buyer_id"])

    inventory_columns = _existing_columns(inspector, "inventory_units")
    if inventory_columns:
        with op.batch_alter_table("inventory_units") as batch_op:
            if "vehicle_request_id" not in inventory_columns:
                batch_op.add_column(sa.Column("vehicle_request_id", sa.Integer(), nullable=True))
            if "raw_payload_json" not in inventory_columns:
                batch_op.add_column(sa.Column("raw_payload_json", sa.JSON(), nullable=True))
            if "created_at" not in inventory_columns:
                batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))
            if "updated_at" not in inventory_columns:
                batch_op.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))
        inspector = sa.inspect(bind)
        _create_index_if_missing(inspector, "inventory_units", "ix_inventory_units_vehicle_request_id", ["vehicle_request_id"])

    conversation_columns = _existing_columns(inspector, "conversations")
    if conversation_columns:
        with op.batch_alter_table("conversations") as batch_op:
            if "policy_snapshot_json" not in conversation_columns:
                batch_op.add_column(sa.Column("policy_snapshot_json", sa.JSON(), nullable=True))
            if "created_at" not in conversation_columns:
                batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))
            if "updated_at" not in conversation_columns:
                batch_op.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))

    message_columns = _existing_columns(inspector, "messages")
    if message_columns:
        with op.batch_alter_table("messages") as batch_op:
            if "buyer_id" not in message_columns:
                batch_op.add_column(sa.Column("buyer_id", sa.Integer(), nullable=True))
            if "trace_id" not in message_columns:
                batch_op.add_column(sa.Column("trace_id", sa.String(), nullable=True))
            if "policy_decision_json" not in message_columns:
                batch_op.add_column(sa.Column("policy_decision_json", sa.JSON(), nullable=True))
            if "requires_buyer_approval" not in message_columns:
                batch_op.add_column(sa.Column("requires_buyer_approval", sa.Boolean(), nullable=True, server_default=sa.false()))
            if "approval_gate_id" not in message_columns:
                batch_op.add_column(sa.Column("approval_gate_id", sa.Integer(), nullable=True))
            if "created_at" not in message_columns:
                batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))
        inspector = sa.inspect(bind)
        _create_index_if_missing(inspector, "messages", "ix_messages_buyer_id", ["buyer_id"])
        _create_index_if_missing(inspector, "messages", "ix_messages_trace_id", ["trace_id"])

    quote_columns = _existing_columns(inspector, "quotes")
    if quote_columns:
        with op.batch_alter_table("quotes") as batch_op:
            if "buyer_id" not in quote_columns:
                batch_op.add_column(sa.Column("buyer_id", sa.Integer(), nullable=True))
            if "vehicle_request_id" not in quote_columns:
                batch_op.add_column(sa.Column("vehicle_request_id", sa.Integer(), nullable=True))
            if "source_type" not in quote_columns:
                batch_op.add_column(sa.Column("source_type", sa.String(), nullable=True))
            if "needs_clarification" not in quote_columns:
                batch_op.add_column(sa.Column("needs_clarification", sa.Boolean(), nullable=True, server_default=sa.false()))
            if "clarification_reason" not in quote_columns:
                batch_op.add_column(sa.Column("clarification_reason", sa.Text(), nullable=True))
            if "raw_parser_output" not in quote_columns:
                batch_op.add_column(sa.Column("raw_parser_output", sa.JSON(), nullable=True))
            if "created_at" not in quote_columns:
                batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))
            if "updated_at" not in quote_columns:
                batch_op.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))
        inspector = sa.inspect(bind)
        _create_index_if_missing(inspector, "quotes", "ix_quotes_buyer_id", ["buyer_id"])
        _create_index_if_missing(inspector, "quotes", "ix_quotes_vehicle_request_id", ["vehicle_request_id"])

    fee_columns = _existing_columns(inspector, "fee_lines")
    if fee_columns:
        with op.batch_alter_table("fee_lines") as batch_op:
            if "needs_clarification" not in fee_columns:
                batch_op.add_column(sa.Column("needs_clarification", sa.Boolean(), nullable=True, server_default=sa.false()))
            if "raw_text" not in fee_columns:
                batch_op.add_column(sa.Column("raw_text", sa.Text(), nullable=True))
            if "created_at" not in fee_columns:
                batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))

    approval_columns = _existing_columns(inspector, "approval_gates")
    if approval_columns:
        with op.batch_alter_table("approval_gates") as batch_op:
            if "vehicle_request_id" not in approval_columns:
                batch_op.add_column(sa.Column("vehicle_request_id", sa.Integer(), nullable=True))
            if "decision_reason" not in approval_columns:
                batch_op.add_column(sa.Column("decision_reason", sa.Text(), nullable=True))
            if "decided_at" not in approval_columns:
                batch_op.add_column(sa.Column("decided_at", sa.DateTime(), nullable=True))
        inspector = sa.inspect(bind)
        _create_index_if_missing(inspector, "approval_gates", "ix_approval_gates_vehicle_request_id", ["vehicle_request_id"])

    audit_columns = _existing_columns(inspector, "audit_events")
    if audit_columns:
        with op.batch_alter_table("audit_events") as batch_op:
            if "buyer_id" not in audit_columns:
                batch_op.add_column(sa.Column("buyer_id", sa.Integer(), nullable=True))
        inspector = sa.inspect(bind)
        _create_index_if_missing(inspector, "audit_events", "ix_audit_events_buyer_id", ["buyer_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    audit_columns = _existing_columns(inspector, "audit_events")
    if "buyer_id" in audit_columns:
        with op.batch_alter_table("audit_events") as batch_op:
            batch_op.drop_column("buyer_id")

    approval_columns = _existing_columns(inspector, "approval_gates")
    if approval_columns:
        with op.batch_alter_table("approval_gates") as batch_op:
            if "decided_at" in approval_columns:
                batch_op.drop_column("decided_at")
            if "decision_reason" in approval_columns:
                batch_op.drop_column("decision_reason")
            if "vehicle_request_id" in approval_columns:
                batch_op.drop_column("vehicle_request_id")

    fee_columns = _existing_columns(inspector, "fee_lines")
    if fee_columns:
        with op.batch_alter_table("fee_lines") as batch_op:
            if "created_at" in fee_columns:
                batch_op.drop_column("created_at")
            if "raw_text" in fee_columns:
                batch_op.drop_column("raw_text")
            if "needs_clarification" in fee_columns:
                batch_op.drop_column("needs_clarification")

    quote_columns = _existing_columns(inspector, "quotes")
    if quote_columns:
        with op.batch_alter_table("quotes") as batch_op:
            for column_name in (
                "updated_at",
                "created_at",
                "raw_parser_output",
                "clarification_reason",
                "needs_clarification",
                "source_type",
                "vehicle_request_id",
                "buyer_id",
            ):
                if column_name in quote_columns:
                    batch_op.drop_column(column_name)

    message_columns = _existing_columns(inspector, "messages")
    if message_columns:
        with op.batch_alter_table("messages") as batch_op:
            for column_name in (
                "created_at",
                "approval_gate_id",
                "requires_buyer_approval",
                "policy_decision_json",
                "trace_id",
                "buyer_id",
            ):
                if column_name in message_columns:
                    batch_op.drop_column(column_name)

    conversation_columns = _existing_columns(inspector, "conversations")
    if conversation_columns:
        with op.batch_alter_table("conversations") as batch_op:
            for column_name in ("updated_at", "created_at", "policy_snapshot_json"):
                if column_name in conversation_columns:
                    batch_op.drop_column(column_name)

    inventory_columns = _existing_columns(inspector, "inventory_units")
    if inventory_columns:
        with op.batch_alter_table("inventory_units") as batch_op:
            for column_name in ("updated_at", "created_at", "raw_payload_json", "vehicle_request_id"):
                if column_name in inventory_columns:
                    batch_op.drop_column(column_name)

    artifact_columns = _existing_columns(inspector, "artifacts")
    if artifact_columns:
        with op.batch_alter_table("artifacts") as batch_op:
            for column_name in ("status", "artifact_type", "storage_key", "buyer_id"):
                if column_name in artifact_columns:
                    batch_op.drop_column(column_name)

    dealer_columns = _existing_columns(inspector, "dealers")
    if dealer_columns:
        with op.batch_alter_table("dealers") as batch_op:
            if "updated_at" in dealer_columns:
                batch_op.drop_column("updated_at")
            if "created_at" in dealer_columns:
                batch_op.drop_column("created_at")
