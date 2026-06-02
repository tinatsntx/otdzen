"""Add launch interest invite approval gate fields

Revision ID: b4e2c9a7d6f1
Revises: a9c8f7e6d5b4
Create Date: 2026-06-02 12:35:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b4e2c9a7d6f1"
down_revision: Union[str, Sequence[str], None] = "a9c8f7e6d5b4"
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
    if "invite_approval_status" not in columns:
        op.add_column(
            TABLE_NAME,
            sa.Column("invite_approval_status", sa.String(), nullable=False, server_default="not_reviewed"),
        )
    if "invite_approval_note" not in columns:
        op.add_column(TABLE_NAME, sa.Column("invite_approval_note", sa.String(), nullable=True))
    if "invite_approval_reviewed_at" not in columns:
        op.add_column(TABLE_NAME, sa.Column("invite_approval_reviewed_at", sa.DateTime(), nullable=True))
    if "invite_approval_reviewed_by" not in columns:
        op.add_column(TABLE_NAME, sa.Column("invite_approval_reviewed_by", sa.String(), nullable=True))

    inspector = sa.inspect(bind)
    if "ix_launch_interests_invite_approval_status" not in _existing_indexes(inspector):
        op.create_index(
            "ix_launch_interests_invite_approval_status",
            TABLE_NAME,
            ["invite_approval_status"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in _existing_tables(inspector):
        return

    if "ix_launch_interests_invite_approval_status" in _existing_indexes(inspector):
        op.drop_index("ix_launch_interests_invite_approval_status", table_name=TABLE_NAME)
        inspector = sa.inspect(bind)

    for column_name in (
        "invite_approval_reviewed_by",
        "invite_approval_reviewed_at",
        "invite_approval_note",
        "invite_approval_status",
    ):
        if column_name in _existing_columns(inspector):
            op.drop_column(TABLE_NAME, column_name)
            inspector = sa.inspect(bind)
