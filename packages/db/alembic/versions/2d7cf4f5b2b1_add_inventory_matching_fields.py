"""Add inventory matching metadata for dealer sourcing

Revision ID: 2d7cf4f5b2b1
Revises: 9c6a6d0f1e42
Create Date: 2026-03-17 22:45:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "2d7cf4f5b2b1"
down_revision: Union[str, Sequence[str], None] = "9c6a6d0f1e42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("inventory_units", sa.Column("year_range", sa.String(), nullable=True))
    op.add_column("inventory_units", sa.Column("make", sa.String(), nullable=True))
    op.add_column("inventory_units", sa.Column("model", sa.String(), nullable=True))
    op.add_column("inventory_units", sa.Column("trim", sa.String(), nullable=True))
    op.add_column("inventory_units", sa.Column("drivetrain", sa.String(), nullable=True))
    op.add_column("inventory_units", sa.Column("source", sa.String(), nullable=True))
    op.add_column("inventory_units", sa.Column("source_metadata", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("inventory_units", "source_metadata")
    op.drop_column("inventory_units", "source")
    op.drop_column("inventory_units", "drivetrain")
    op.drop_column("inventory_units", "trim")
    op.drop_column("inventory_units", "model")
    op.drop_column("inventory_units", "make")
    op.drop_column("inventory_units", "year_range")
