"""Add message-level persistence for dealer event tags

Revision ID: 4c2a6b1d9e7f
Revises: 0f6a1e2d9b31
Create Date: 2026-03-31 13:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4c2a6b1d9e7f"
down_revision: Union[str, Sequence[str], None] = "0f6a1e2d9b31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("dealer_event_tags") as batch_op:
        batch_op.add_column(sa.Column("message_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_dealer_event_tags_message_id_messages",
            "messages",
            ["message_id"],
            ["id"],
        )
        batch_op.create_index("ix_dealer_event_tags_message_id", ["message_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("dealer_event_tags") as batch_op:
        batch_op.drop_index("ix_dealer_event_tags_message_id")
        batch_op.drop_constraint("fk_dealer_event_tags_message_id_messages", type_="foreignkey")
        batch_op.drop_column("message_id")
