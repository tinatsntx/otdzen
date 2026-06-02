"""Add launch interest capture

Revision ID: f1b2c3d4e5a6
Revises: e7c4d2a9b8f1
Create Date: 2026-06-02 08:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1b2c3d4e5a6"
down_revision: Union[str, Sequence[str], None] = "e7c4d2a9b8f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "launch_interests"


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, index_name: str, columns: list[str], *, unique: bool = False) -> None:
    if index_name in _existing_indexes(inspector, TABLE_NAME):
        return
    op.create_index(index_name, TABLE_NAME, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if TABLE_NAME not in _existing_tables(inspector):
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("email", sa.String(), nullable=False),
            sa.Column("normalized_email", sa.String(), nullable=False),
            sa.Column("package_id", sa.String(), nullable=False),
            sa.Column("zip_or_state", sa.String(), nullable=False),
            sa.Column("vehicle_year_make_model", sa.String(), nullable=True),
            sa.Column("timing", sa.String(), nullable=True),
            sa.Column("source", sa.String(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("normalized_email", "package_id", name="uq_launch_interests_email_package"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_launch_interests_id", ["id"], False),
        ("ix_launch_interests_normalized_email", ["normalized_email"], False),
        ("ix_launch_interests_package_id", ["package_id"], False),
        ("ix_launch_interests_created_at", ["created_at"], False),
        ("ix_launch_interests_email_package", ["normalized_email", "package_id"], False),
    ):
        _create_index_if_missing(inspector, index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in _existing_tables(inspector):
        return
    for index_name in (
        "ix_launch_interests_email_package",
        "ix_launch_interests_created_at",
        "ix_launch_interests_package_id",
        "ix_launch_interests_normalized_email",
        "ix_launch_interests_id",
    ):
        if index_name in _existing_indexes(inspector, TABLE_NAME):
            op.drop_index(index_name, table_name=TABLE_NAME)
            inspector = sa.inspect(bind)
    op.drop_table(TABLE_NAME)
