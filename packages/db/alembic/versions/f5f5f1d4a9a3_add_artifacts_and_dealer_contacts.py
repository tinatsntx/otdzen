"""Add artifacts and dealer contacts

Revision ID: f5f5f1d4a9a3
Revises: a4c1b7d2d9f0
Create Date: 2026-03-17 00:05:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f5f5f1d4a9a3"
down_revision: Union[str, Sequence[str], None] = "a4c1b7d2d9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("dealers", sa.Column("contact_name", sa.String(), nullable=True))
    op.add_column("dealers", sa.Column("contact_email", sa.String(), nullable=True))

    op.create_table(
        "artifacts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("extracted_text", sa.String(), nullable=True),
        sa.Column("uploaded_by_email", sa.String(), nullable=True),
        sa.Column("blob_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_artifacts_id"), "artifacts", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_artifacts_id"), table_name="artifacts")
    op.drop_table("artifacts")
    op.drop_column("dealers", "contact_email")
    op.drop_column("dealers", "contact_name")
