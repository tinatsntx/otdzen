"""Extend auth identities for Google OIDC

Revision ID: 4b7e9c2d1a6f
Revises: f0c9d8e7a6b5
Create Date: 2026-06-17 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4b7e9c2d1a6f"
down_revision: Union[str, Sequence[str], None] = "f0c9d8e7a6b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "auth_identities"
PROVIDER_SUBJECT_CONSTRAINT = "uq_auth_identities_provider_subject"


def _existing_columns(inspector) -> set[str]:
    return {column["name"] for column in inspector.get_columns(TABLE_NAME)}


def _existing_constraints(inspector) -> set[str]:
    return {
        constraint["name"]
        for constraint in inspector.get_unique_constraints(TABLE_NAME)
        if constraint.get("name")
    }


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in set(inspector.get_table_names()):
        return

    columns = _existing_columns(inspector)
    with op.batch_alter_table(TABLE_NAME) as batch_op:
        if "name" not in columns:
            batch_op.add_column(sa.Column("name", sa.String(), nullable=True))
        if "picture_url" not in columns:
            batch_op.add_column(sa.Column("picture_url", sa.String(), nullable=True))

    inspector = sa.inspect(bind)
    if PROVIDER_SUBJECT_CONSTRAINT not in _existing_constraints(inspector):
        with op.batch_alter_table(TABLE_NAME) as batch_op:
            batch_op.create_unique_constraint(PROVIDER_SUBJECT_CONSTRAINT, ["provider", "subject"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if TABLE_NAME not in set(inspector.get_table_names()):
        return

    constraints = _existing_constraints(inspector)
    columns = _existing_columns(inspector)
    with op.batch_alter_table(TABLE_NAME) as batch_op:
        if PROVIDER_SUBJECT_CONSTRAINT in constraints:
            batch_op.drop_constraint(PROVIDER_SUBJECT_CONSTRAINT, type_="unique")
        if "picture_url" in columns:
            batch_op.drop_column("picture_url")
        if "name" in columns:
            batch_op.drop_column("name")
