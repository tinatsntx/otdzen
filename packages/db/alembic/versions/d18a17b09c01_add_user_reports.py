"""Add durable user report evidence and delivery receipts."""

from alembic import op
import sqlalchemy as sa

revision = "d18a17b09c01"
down_revision = "c0d1e2f3a4b5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("buyer_id", sa.Integer(), sa.ForeignKey("buyers.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("route", sa.String(2048), nullable=False),
        sa.Column("app_version", sa.String(100), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("screenshot_content_type", sa.String(32), nullable=False),
        sa.Column("screenshot_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("issue_id", sa.String(100), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("buyer_id", "idempotency_key", name="uq_user_reports_buyer_key"),
    )
    op.create_index("ix_user_reports_buyer_created", "user_reports", ["buyer_id", "created_at"])


def downgrade():
    op.drop_index("ix_user_reports_buyer_created", table_name="user_reports")
    op.drop_table("user_reports")
