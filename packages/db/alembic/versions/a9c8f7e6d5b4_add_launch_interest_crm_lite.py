"""Add launch interest CRM lite fields

Revision ID: a9c8f7e6d5b4
Revises: f1b2c3d4e5a6
Create Date: 2026-06-02 10:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a9c8f7e6d5b4"
down_revision: Union[str, Sequence[str], None] = "f1b2c3d4e5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "launch_interests"


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_columns(inspector) -> set[str]:
    if TABLE_NAME not in _existing_tables(inspector):
        return set()
    return {column["name"] for column in inspector.get_columns(TABLE_NAME)}


def _existing_indexes(inspector) -> set[str]:
    if TABLE_NAME not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(TABLE_NAME)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in _existing_tables(inspector):
        return

    columns = _existing_columns(inspector)
    if "status" not in columns:
        op.add_column(
            TABLE_NAME,
            sa.Column("status", sa.String(), nullable=False, server_default="new"),
        )
    if "internal_note" not in columns:
        op.add_column(TABLE_NAME, sa.Column("internal_note", sa.String(), nullable=True))
    if "reviewed_at" not in columns:
        op.add_column(TABLE_NAME, sa.Column("reviewed_at", sa.DateTime(), nullable=True))

    inspector = sa.inspect(bind)
    if "ix_launch_interests_status" not in _existing_indexes(inspector):
        op.create_index("ix_launch_interests_status", TABLE_NAME, ["status"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in _existing_tables(inspector):
        return

    if "ix_launch_interests_status" in _existing_indexes(inspector):
        op.drop_index("ix_launch_interests_status", table_name=TABLE_NAME)
        inspector = sa.inspect(bind)

    for column_name in ("reviewed_at", "internal_note", "status"):
        if column_name in _existing_columns(inspector):
            op.drop_column(TABLE_NAME, column_name)
            inspector = sa.inspect(bind)
