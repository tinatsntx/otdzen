"""Add request search city

Revision ID: 0f6a1e2d9b31
Revises: d3c1f8a42ab7
Create Date: 2026-03-23 20:05:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0f6a1e2d9b31"
down_revision: Union[str, Sequence[str], None] = "d3c1f8a42ab7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("vehicle_requests", sa.Column("search_city", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("vehicle_requests", "search_city")
