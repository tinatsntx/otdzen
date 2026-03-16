"""Add operator users

Revision ID: a4c1b7d2d9f0
Revises: ce97e60123a0
Create Date: 2026-03-16 16:05:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a4c1b7d2d9f0"
down_revision: Union[str, Sequence[str], None] = "ce97e60123a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE actortype ADD VALUE IF NOT EXISTS 'OPERATOR'")

    op.create_table(
        "operator_users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_operator_users_email"), "operator_users", ["email"], unique=True)
    op.create_index(op.f("ix_operator_users_id"), "operator_users", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_operator_users_id"), table_name="operator_users")
    op.drop_index(op.f("ix_operator_users_email"), table_name="operator_users")
    op.drop_table("operator_users")
