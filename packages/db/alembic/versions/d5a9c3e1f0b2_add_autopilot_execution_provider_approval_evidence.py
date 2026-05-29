"""Add autopilot execution provider approval evidence

Revision ID: d5a9c3e1f0b2
Revises: c9f1a2b3d4e5
Create Date: 2026-05-29 20:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5a9c3e1f0b2"
down_revision: Union[str, Sequence[str], None] = "c9f1a2b3d4e5"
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

    if "autopilot_execution_provider_approval_evidence" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_execution_provider_approval_evidence",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("provider_name", sa.String(), nullable=False),
            sa.Column("checklist_key", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("source_ref", sa.String(), nullable=True),
            sa.Column("reviewer", sa.String(), nullable=False),
            sa.Column("reviewer_operator_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["reviewer_operator_id"], ["operator_users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_execution_provider_approval_evidence_id", ["id"], False),
        ("ix_autopilot_execution_provider_approval_evidence_provider_name", ["provider_name"], False),
        ("ix_autopilot_execution_provider_approval_evidence_checklist_key", ["checklist_key"], False),
        ("ix_autopilot_execution_provider_approval_evidence_status", ["status"], False),
        ("ix_autopilot_execution_provider_approval_evidence_reviewer", ["reviewer"], False),
        (
            "ix_autopilot_execution_provider_approval_evidence_reviewer_operator_id",
            ["reviewer_operator_id"],
            False,
        ),
        ("ix_autopilot_execution_provider_approval_evidence_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(
            inspector,
            "autopilot_execution_provider_approval_evidence",
            index_name,
            columns,
            unique=unique,
        )
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "autopilot_execution_provider_approval_evidence" in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_execution_provider_approval_evidence_created_at",
            "ix_autopilot_execution_provider_approval_evidence_reviewer_operator_id",
            "ix_autopilot_execution_provider_approval_evidence_reviewer",
            "ix_autopilot_execution_provider_approval_evidence_status",
            "ix_autopilot_execution_provider_approval_evidence_checklist_key",
            "ix_autopilot_execution_provider_approval_evidence_provider_name",
            "ix_autopilot_execution_provider_approval_evidence_id",
        ):
            if index_name in _existing_indexes(inspector, "autopilot_execution_provider_approval_evidence"):
                op.drop_index(index_name, table_name="autopilot_execution_provider_approval_evidence")
                inspector = sa.inspect(bind)
        op.drop_table("autopilot_execution_provider_approval_evidence")
