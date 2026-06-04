"""Expand ZenGuide records

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e6f7
Create Date: 2026-06-04 13:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a8"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _columns(inspector, table_name: str) -> set[str]:
    if table_name not in _tables(inspector):
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _add_column_if_missing(inspector, table_name: str, column: sa.Column) -> None:
    if column.name in _columns(inspector, table_name):
        return
    op.add_column(table_name, column)


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str]) -> None:
    if index_name in _indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    _add_column_if_missing(inspector, "policy_decisions", sa.Column("disclosure_required", sa.Boolean(), nullable=True))

    inspector = sa.inspect(bind)
    _add_column_if_missing(inspector, "zenguide_messages", sa.Column("buyer_id", sa.Integer(), nullable=True))
    _add_column_if_missing(inspector, "zenguide_messages", sa.Column("source_record_refs", sa.JSON(), nullable=True))
    _add_column_if_missing(inspector, "zenguide_messages", sa.Column("model_trace_id", sa.String(), nullable=True))
    _add_column_if_missing(inspector, "zenguide_messages", sa.Column("policy_decision_id", sa.Integer(), nullable=True))

    inspector = sa.inspect(bind)
    _add_column_if_missing(inspector, "zenguide_recommendations", sa.Column("severity", sa.String(), nullable=True))
    _add_column_if_missing(inspector, "zenguide_action_drafts", sa.Column("draft_subject", sa.String(), nullable=True))

    inspector = sa.inspect(bind)
    for table_name, index_name, columns in [
        ("zenguide_messages", "ix_zenguide_messages_buyer_id", ["buyer_id"]),
        ("zenguide_messages", "ix_zenguide_messages_model_trace_id", ["model_trace_id"]),
        ("zenguide_messages", "ix_zenguide_messages_policy_decision_id", ["policy_decision_id"]),
        ("zenguide_recommendations", "ix_zenguide_recommendations_severity", ["severity"]),
    ]:
        _create_index_if_missing(inspector, table_name, index_name, columns)

    inspector = sa.inspect(bind)
    tables = _tables(inspector)
    if "zenguide_context_snapshots" not in tables:
        op.create_table(
            "zenguide_context_snapshots",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("session_id", sa.Integer(), nullable=True),
            sa.Column("context_type", sa.String(), nullable=False),
            sa.Column("context_id", sa.String(), nullable=True),
            sa.Column("summary_json", sa.JSON(), nullable=True),
            sa.Column("source_record_refs", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["session_id"], ["zenguide_sessions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_zenguide_context_snapshots_id": ["id"],
        "ix_zenguide_context_snapshots_buyer_id": ["buyer_id"],
        "ix_zenguide_context_snapshots_session_id": ["session_id"],
        "ix_zenguide_context_snapshots_context_type": ["context_type"],
        "ix_zenguide_context_snapshots_context_id": ["context_id"],
        "ix_zenguide_context_snapshots_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "zenguide_context_snapshots", index_name, columns)

    inspector = sa.inspect(bind)
    tables = _tables(inspector)
    if "zenguide_insight_cards" not in tables:
        op.create_table(
            "zenguide_insight_cards",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("context_type", sa.String(), nullable=False),
            sa.Column("context_id", sa.String(), nullable=True),
            sa.Column("card_type", sa.String(), nullable=False),
            sa.Column("title", sa.String(), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("severity", sa.String(), nullable=False, server_default="info"),
            sa.Column("action_label", sa.String(), nullable=True),
            sa.Column("action_payload", sa.JSON(), nullable=True),
            sa.Column("source_record_refs", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="active"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_zenguide_insight_cards_id": ["id"],
        "ix_zenguide_insight_cards_buyer_id": ["buyer_id"],
        "ix_zenguide_insight_cards_context_type": ["context_type"],
        "ix_zenguide_insight_cards_context_id": ["context_id"],
        "ix_zenguide_insight_cards_card_type": ["card_type"],
        "ix_zenguide_insight_cards_severity": ["severity"],
        "ix_zenguide_insight_cards_status": ["status"],
        "ix_zenguide_insight_cards_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "zenguide_insight_cards", index_name, columns)


def downgrade() -> None:
    for table_name in ["zenguide_insight_cards", "zenguide_context_snapshots"]:
        op.drop_table(table_name)
    for table_name, column_name in [
        ("zenguide_action_drafts", "draft_subject"),
        ("zenguide_recommendations", "severity"),
        ("zenguide_messages", "policy_decision_id"),
        ("zenguide_messages", "model_trace_id"),
        ("zenguide_messages", "source_record_refs"),
        ("zenguide_messages", "buyer_id"),
        ("policy_decisions", "disclosure_required"),
    ]:
        try:
            op.drop_column(table_name, column_name)
        except Exception:
            pass
