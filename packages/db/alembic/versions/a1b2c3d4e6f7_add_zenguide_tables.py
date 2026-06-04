"""Add ZenGuide assistant tables

Revision ID: a1b2c3d4e6f7
Revises: d4e5f6a7b8c9
Create Date: 2026-06-04 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e6f7"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(
    inspector,
    table_name: str,
    index_name: str,
    columns: list[str],
    *,
    unique: bool = False,
) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)

    if "policy_decisions" not in tables:
        op.create_table(
            "policy_decisions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("action_type", sa.String(), nullable=False),
            sa.Column("target_entity_type", sa.String(), nullable=True),
            sa.Column("target_entity_id", sa.String(), nullable=True),
            sa.Column("decision", sa.String(), nullable=False),
            sa.Column("reasons", sa.JSON(), nullable=True),
            sa.Column("required_approval_gate_type", sa.String(), nullable=True),
            sa.Column("disclosure_text", sa.Text(), nullable=True),
            sa.Column("evaluated_payload", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_policy_decisions_id": ["id"],
        "ix_policy_decisions_buyer_id": ["buyer_id"],
        "ix_policy_decisions_action_type": ["action_type"],
        "ix_policy_decisions_target_entity_type": ["target_entity_type"],
        "ix_policy_decisions_target_entity_id": ["target_entity_id"],
        "ix_policy_decisions_decision": ["decision"],
        "ix_policy_decisions_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "policy_decisions", index_name, columns)

    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    if "zenguide_sessions" not in tables:
        op.create_table(
            "zenguide_sessions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("context_type", sa.String(), nullable=False),
            sa.Column("context_id", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="active"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_zenguide_sessions_id": ["id"],
        "ix_zenguide_sessions_buyer_id": ["buyer_id"],
        "ix_zenguide_sessions_context_type": ["context_type"],
        "ix_zenguide_sessions_context_id": ["context_id"],
        "ix_zenguide_sessions_status": ["status"],
        "ix_zenguide_sessions_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "zenguide_sessions", index_name, columns)

    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    if "zenguide_messages" not in tables:
        op.create_table(
            "zenguide_messages",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("session_id", sa.Integer(), nullable=False),
            sa.Column("role", sa.String(), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("structured_payload", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["session_id"], ["zenguide_sessions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_zenguide_messages_id": ["id"],
        "ix_zenguide_messages_session_id": ["session_id"],
        "ix_zenguide_messages_role": ["role"],
        "ix_zenguide_messages_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "zenguide_messages", index_name, columns)

    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    if "zenguide_recommendations" not in tables:
        op.create_table(
            "zenguide_recommendations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("session_id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("context_type", sa.String(), nullable=False),
            sa.Column("context_id", sa.String(), nullable=True),
            sa.Column("recommendation_type", sa.String(), nullable=False),
            sa.Column("title", sa.String(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="suggested"),
            sa.Column("source_record_refs", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["session_id"], ["zenguide_sessions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_zenguide_recommendations_id": ["id"],
        "ix_zenguide_recommendations_session_id": ["session_id"],
        "ix_zenguide_recommendations_buyer_id": ["buyer_id"],
        "ix_zenguide_recommendations_context_type": ["context_type"],
        "ix_zenguide_recommendations_context_id": ["context_id"],
        "ix_zenguide_recommendations_recommendation_type": ["recommendation_type"],
        "ix_zenguide_recommendations_status": ["status"],
        "ix_zenguide_recommendations_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "zenguide_recommendations", index_name, columns)

    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    if "zenguide_action_drafts" not in tables:
        op.create_table(
            "zenguide_action_drafts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("session_id", sa.Integer(), nullable=True),
            sa.Column("action_type", sa.String(), nullable=False),
            sa.Column("target_entity_type", sa.String(), nullable=True),
            sa.Column("target_entity_id", sa.String(), nullable=True),
            sa.Column("draft_body", sa.Text(), nullable=False),
            sa.Column("structured_payload", sa.JSON(), nullable=True),
            sa.Column("policy_decision_id", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["policy_decision_id"], ["policy_decisions.id"]),
            sa.ForeignKeyConstraint(["session_id"], ["zenguide_sessions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in {
        "ix_zenguide_action_drafts_id": ["id"],
        "ix_zenguide_action_drafts_buyer_id": ["buyer_id"],
        "ix_zenguide_action_drafts_session_id": ["session_id"],
        "ix_zenguide_action_drafts_action_type": ["action_type"],
        "ix_zenguide_action_drafts_target_entity_type": ["target_entity_type"],
        "ix_zenguide_action_drafts_target_entity_id": ["target_entity_id"],
        "ix_zenguide_action_drafts_policy_decision_id": ["policy_decision_id"],
        "ix_zenguide_action_drafts_status": ["status"],
        "ix_zenguide_action_drafts_created_at": ["created_at"],
    }.items():
        _create_index_if_missing(inspector, "zenguide_action_drafts", index_name, columns)


def downgrade() -> None:
    for table_name in [
        "zenguide_action_drafts",
        "zenguide_recommendations",
        "zenguide_messages",
        "zenguide_sessions",
    ]:
        op.drop_table(table_name)
