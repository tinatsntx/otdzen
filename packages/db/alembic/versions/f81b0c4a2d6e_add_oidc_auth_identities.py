"""Add OIDC auth identities

Revision ID: f81b0c4a2d6e
Revises: b6a2c9d8e4f0
Create Date: 2026-05-28 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f81b0c4a2d6e"
down_revision: Union[str, Sequence[str], None] = "b6a2c9d8e4f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "auth_identities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("issuer", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("issuer", "subject", name="uq_auth_identities_issuer_subject"),
    )
    op.create_index(op.f("ix_auth_identities_buyer_id"), "auth_identities", ["buyer_id"], unique=False)
    op.create_index(op.f("ix_auth_identities_id"), "auth_identities", ["id"], unique=False)
    op.create_index(op.f("ix_auth_identities_issuer"), "auth_identities", ["issuer"], unique=False)
    op.create_index(op.f("ix_auth_identities_subject"), "auth_identities", ["subject"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_auth_identities_subject"), table_name="auth_identities")
    op.drop_index(op.f("ix_auth_identities_issuer"), table_name="auth_identities")
    op.drop_index(op.f("ix_auth_identities_id"), table_name="auth_identities")
    op.drop_index(op.f("ix_auth_identities_buyer_id"), table_name="auth_identities")
    op.drop_table("auth_identities")
