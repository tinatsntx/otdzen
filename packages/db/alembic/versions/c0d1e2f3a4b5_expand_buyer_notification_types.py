"""Expand buyer notification types, preference columns, and bounce suppression.

Adds payment receipt, refund, cancellation, dealer-reply, and report-ready
notification types to the deliveries CHECK constraint, adds per-type
preference columns for the non-transactional additions, and adds provider
bounce/complaint suppression fields.
"""
from alembic import op
import sqlalchemy as sa

revision = "c0d1e2f3a4b5"
down_revision = "b096ios0909"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "buyer_notification_preferences",
        sa.Column("dealer_reply_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "buyer_notification_preferences",
        sa.Column("report_ready_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "buyer_notification_preferences",
        sa.Column("email_suppressed_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "buyer_notification_preferences",
        sa.Column("email_suppression_reason", sa.String(), nullable=True),
    )
    with op.batch_alter_table("buyer_notification_deliveries") as batch:
        batch.drop_constraint(
            "ck_buyer_notification_deliveries_type",
            type_="check",
        )
        batch.create_check_constraint(
            "ck_buyer_notification_deliveries_type",
            "notification_type IN ("
            "'new_quote', 'pending_approval', 'run_completion', "
            "'payment_receipt', 'refund_issued', 'pilot_cancelled', "
            "'dealer_reply_no_quote', 'report_ready'"
            ")",
        )


def downgrade():
    with op.batch_alter_table("buyer_notification_deliveries") as batch:
        batch.drop_constraint(
            "ck_buyer_notification_deliveries_type",
            type_="check",
        )
        batch.create_check_constraint(
            "ck_buyer_notification_deliveries_type",
            "notification_type IN ('new_quote', 'pending_approval', 'run_completion')",
        )
    with op.batch_alter_table("buyer_notification_preferences") as batch:
        batch.drop_column("email_suppression_reason")
        batch.drop_column("email_suppressed_at")
        batch.drop_column("report_ready_enabled")
        batch.drop_column("dealer_reply_enabled")
