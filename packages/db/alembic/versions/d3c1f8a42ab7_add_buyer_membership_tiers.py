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
    op.add_column("buyers", sa.Column("subscription_tier", sa.String(), nullable=True))
    op.execute("UPDATE buyers SET subscription_tier = 'pro' WHERE subscription_tier IS NULL")
    op.alter_column("buyers", "subscription_tier", nullable=False, server_default="free")


def downgrade() -> None:
    op.drop_column("buyers", "subscription_tier")
