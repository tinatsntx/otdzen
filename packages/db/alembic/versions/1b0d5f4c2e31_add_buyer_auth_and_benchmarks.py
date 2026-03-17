"""Add buyer auth, benchmark snapshots, and threaded messaging fields

Revision ID: 1b0d5f4c2e31
Revises: f5f5f1d4a9a3
Create Date: 2026-03-17 19:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "1b0d5f4c2e31"
down_revision: Union[str, Sequence[str], None] = "f5f5f1d4a9a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("buyers", sa.Column("password_hash", sa.String(), nullable=True))
    op.add_column("buyers", sa.Column("active", sa.Boolean(), nullable=True))
    op.add_column("buyers", sa.Column("last_login_at", sa.DateTime(), nullable=True))

    op.add_column("vehicle_requests", sa.Column("notes", sa.String(), nullable=True))
    op.add_column("vehicle_requests", sa.Column("created_at", sa.DateTime(), nullable=True))
    op.add_column("vehicle_requests", sa.Column("updated_at", sa.DateTime(), nullable=True))

    op.add_column("conversations", sa.Column("subject_line", sa.String(), nullable=True))
    op.add_column("conversations", sa.Column("thread_token", sa.String(), nullable=True))
    op.add_column("conversations", sa.Column("dealer_email", sa.String(), nullable=True))
    op.add_column("conversations", sa.Column("last_message_at", sa.DateTime(), nullable=True))

    op.add_column("messages", sa.Column("from_address", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("to_address", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("external_message_id", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("in_reply_to", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("thread_id", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("policy_status", sa.String(), nullable=True))

    op.add_column("quotes", sa.Column("clean_out_the_door_total", sa.Float(), nullable=True))

    op.add_column("approval_gates", sa.Column("message_id", sa.Integer(), nullable=True))
    op.add_column("approval_gates", sa.Column("metadata_json", sa.JSON(), nullable=True))

    op.create_table(
        "benchmark_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("basis_quote_id", sa.Integer(), nullable=True),
        sa.Column("sample_size", sa.Integer(), nullable=True),
        sa.Column("best_clean_otd", sa.Float(), nullable=False),
        sa.Column("median_clean_otd", sa.Float(), nullable=False),
        sa.Column("target_low_otd", sa.Float(), nullable=False),
        sa.Column("target_high_otd", sa.Float(), nullable=False),
        sa.Column("strong_deal_threshold", sa.Float(), nullable=False),
        sa.Column("walk_away_threshold", sa.Float(), nullable=False),
        sa.Column("recommended_next_counter", sa.Float(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.ForeignKeyConstraint(["basis_quote_id"], ["quotes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_benchmark_snapshots_id"), "benchmark_snapshots", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_benchmark_snapshots_id"), table_name="benchmark_snapshots")
    op.drop_table("benchmark_snapshots")

    op.drop_column("approval_gates", "metadata_json")
    op.drop_column("approval_gates", "message_id")

    op.drop_column("quotes", "clean_out_the_door_total")

    op.drop_column("messages", "policy_status")
    op.drop_column("messages", "thread_id")
    op.drop_column("messages", "in_reply_to")
    op.drop_column("messages", "external_message_id")
    op.drop_column("messages", "to_address")
    op.drop_column("messages", "from_address")

    op.drop_column("conversations", "last_message_at")
    op.drop_column("conversations", "dealer_email")
    op.drop_column("conversations", "thread_token")
    op.drop_column("conversations", "subject_line")

    op.drop_column("vehicle_requests", "updated_at")
    op.drop_column("vehicle_requests", "created_at")
    op.drop_column("vehicle_requests", "notes")

    op.drop_column("buyers", "last_login_at")
    op.drop_column("buyers", "active")
    op.drop_column("buyers", "password_hash")
