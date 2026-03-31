"""Add buyer membership tiers

Revision ID: d3c1f8a42ab7
Revises: b8e7d2f1c4a6
Create Date: 2026-03-19 20:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d3c1f8a42ab7"
down_revision: Union[str, Sequence[str], None] = "b8e7d2f1c4a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("buyers")}
    if "subscription_tier" not in existing_columns:
        with op.batch_alter_table("buyers") as batch_op:
            batch_op.add_column(sa.Column("subscription_tier", sa.String(), nullable=True))
    op.execute("UPDATE buyers SET subscription_tier = 'pro' WHERE subscription_tier IS NULL")
    with op.batch_alter_table("buyers") as batch_op:
        batch_op.alter_column("subscription_tier", nullable=False, server_default="free")


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("buyers")}
    if "subscription_tier" in existing_columns:
        with op.batch_alter_table("buyers") as batch_op:
            batch_op.drop_column("subscription_tier")
