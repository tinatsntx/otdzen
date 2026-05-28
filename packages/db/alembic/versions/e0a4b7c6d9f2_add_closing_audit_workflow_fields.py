"""Add closing audit workflow fields

Revision ID: e0a4b7c6d9f2
Revises: d9f3e8a1b2c7
Create Date: 2026-05-28 20:15:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e0a4b7c6d9f2"
down_revision: Union[str, Sequence[str], None] = "d9f3e8a1b2c7"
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


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    audit_columns = _existing_columns(inspector, "closing_audits")
    if audit_columns:
        with op.batch_alter_table("closing_audits") as batch_op:
            if "acknowledged_at" not in audit_columns:
                batch_op.add_column(sa.Column("acknowledged_at", sa.DateTime(), nullable=True))
            if "acknowledged_by_buyer_id" not in audit_columns:
                batch_op.add_column(sa.Column("acknowledged_by_buyer_id", sa.Integer(), nullable=True))
            if "acknowledgement_note" not in audit_columns:
                batch_op.add_column(sa.Column("acknowledgement_note", sa.Text(), nullable=True))
            if "clarification_message_id" not in audit_columns:
                batch_op.add_column(sa.Column("clarification_message_id", sa.Integer(), nullable=True))
            if "clarification_requested_at" not in audit_columns:
                batch_op.add_column(sa.Column("clarification_requested_at", sa.DateTime(), nullable=True))
        inspector = sa.inspect(bind)
        if "ix_closing_audits_clarification_message_id" not in _existing_indexes(inspector, "closing_audits"):
            op.create_index(
                "ix_closing_audits_clarification_message_id",
                "closing_audits",
                ["clarification_message_id"],
                unique=False,
            )

    drift_columns = _existing_columns(inspector, "closing_drift_items")
    if drift_columns:
        with op.batch_alter_table("closing_drift_items") as batch_op:
            if "acknowledged_at" not in drift_columns:
                batch_op.add_column(sa.Column("acknowledged_at", sa.DateTime(), nullable=True))
            if "acknowledged_by_buyer_id" not in drift_columns:
                batch_op.add_column(sa.Column("acknowledged_by_buyer_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    audit_columns = _existing_columns(inspector, "closing_audits")
    if "ix_closing_audits_clarification_message_id" in _existing_indexes(inspector, "closing_audits"):
        op.drop_index("ix_closing_audits_clarification_message_id", table_name="closing_audits")
    if audit_columns:
        with op.batch_alter_table("closing_audits") as batch_op:
            for column_name in (
                "clarification_requested_at",
                "clarification_message_id",
                "acknowledgement_note",
                "acknowledged_by_buyer_id",
                "acknowledged_at",
            ):
                if column_name in audit_columns:
                    batch_op.drop_column(column_name)

    drift_columns = _existing_columns(inspector, "closing_drift_items")
    if drift_columns:
        with op.batch_alter_table("closing_drift_items") as batch_op:
            for column_name in ("acknowledged_by_buyer_id", "acknowledged_at"):
                if column_name in drift_columns:
                    batch_op.drop_column(column_name)
