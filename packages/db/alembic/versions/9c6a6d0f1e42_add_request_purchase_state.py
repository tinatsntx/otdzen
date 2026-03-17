"""Add request purchase state and dealer coverage status

Revision ID: 9c6a6d0f1e42
Revises: 1b0d5f4c2e31
Create Date: 2026-03-17 14:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9c6a6d0f1e42"
down_revision: Union[str, Sequence[str], None] = "1b0d5f4c2e31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE requeststatus ADD VALUE IF NOT EXISTS 'NO_DEALER_COVERAGE'")

    op.add_column("vehicle_requests", sa.Column("purchase_state", sa.String(), nullable=True))
    if bind.dialect.name == "sqlite":
        op.execute(
            """
            UPDATE vehicle_requests
            SET purchase_state = (
                SELECT buyers.home_state
                FROM buyers
                WHERE buyers.id = vehicle_requests.buyer_id
            )
            WHERE vehicle_requests.purchase_state IS NULL
            """
        )
    else:
        op.execute(
            """
            UPDATE vehicle_requests
            SET purchase_state = buyers.home_state
            FROM buyers
            WHERE vehicle_requests.buyer_id = buyers.id
              AND vehicle_requests.purchase_state IS NULL
            """
        )


def downgrade() -> None:
    op.drop_column("vehicle_requests", "purchase_state")
