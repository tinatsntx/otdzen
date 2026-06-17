"""Add provider subject and Apple profile fields

Revision ID: 9c1e7a4b6d2f
Revises: 4b7e9c2d1a6f
Create Date: 2026-06-17 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c1e7a4b6d2f"
down_revision: Union[str, Sequence[str], None] = "4b7e9c2d1a6f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "auth_identities"
PROVIDER_SUBJECT_CONSTRAINT = "uq_auth_identities_provider_provider_subject"
PROVIDER_SUBJECT_INDEX = "ix_auth_identities_provider_subject"
EMAIL_INDEX = "ix_auth_identities_email"


def _table_names(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_columns(inspector) -> set[str]:
    return {column["name"] for column in inspector.get_columns(TABLE_NAME)}


def _existing_indexes(inspector) -> set[str]:
    return {index["name"] for index in inspector.get_indexes(TABLE_NAME) if index.get("name")}


def _existing_constraints(inspector) -> set[str]:
    return {
        constraint["name"]
        for constraint in inspector.get_unique_constraints(TABLE_NAME)
        if constraint.get("name")
    }


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in _table_names(inspector):
        return

    columns = _existing_columns(inspector)
    with op.batch_alter_table(TABLE_NAME) as batch_op:
        if "provider_subject" not in columns:
            batch_op.add_column(sa.Column("provider_subject", sa.String(), nullable=True))
        if "raw_profile_json" not in columns:
            batch_op.add_column(sa.Column("raw_profile_json", sa.JSON(), nullable=True))

    inspector = sa.inspect(bind)
    columns = _existing_columns(inspector)
    if "provider_subject" in columns:
        op.execute(
            sa.text(
                "UPDATE auth_identities "
                "SET provider_subject = subject "
                "WHERE provider_subject IS NULL OR provider_subject = ''"
            )
        )
        with op.batch_alter_table(TABLE_NAME) as batch_op:
            batch_op.alter_column("provider_subject", existing_type=sa.String(), nullable=False)

    inspector = sa.inspect(bind)
    indexes = _existing_indexes(inspector)
    constraints = _existing_constraints(inspector)
    with op.batch_alter_table(TABLE_NAME) as batch_op:
        if PROVIDER_SUBJECT_INDEX not in indexes:
            batch_op.create_index(PROVIDER_SUBJECT_INDEX, ["provider_subject"], unique=False)
        if EMAIL_INDEX not in indexes:
            batch_op.create_index(EMAIL_INDEX, ["email"], unique=False)
        if PROVIDER_SUBJECT_CONSTRAINT not in constraints:
            batch_op.create_unique_constraint(PROVIDER_SUBJECT_CONSTRAINT, ["provider", "provider_subject"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in _table_names(inspector):
        return

    columns = _existing_columns(inspector)
    indexes = _existing_indexes(inspector)
    constraints = _existing_constraints(inspector)
    with op.batch_alter_table(TABLE_NAME) as batch_op:
        if PROVIDER_SUBJECT_CONSTRAINT in constraints:
            batch_op.drop_constraint(PROVIDER_SUBJECT_CONSTRAINT, type_="unique")
        if EMAIL_INDEX in indexes:
            batch_op.drop_index(EMAIL_INDEX)
        if PROVIDER_SUBJECT_INDEX in indexes:
            batch_op.drop_index(PROVIDER_SUBJECT_INDEX)
        if "raw_profile_json" in columns:
            batch_op.drop_column("raw_profile_json")
        if "provider_subject" in columns:
            batch_op.drop_column("provider_subject")
