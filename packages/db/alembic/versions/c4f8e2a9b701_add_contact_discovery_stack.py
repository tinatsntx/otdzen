"""Add contact discovery attempts and webchat transcripts

Revision ID: c4f8e2a9b701
Revises: 8b1d4e6c9a2f
Create Date: 2026-04-01 09:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4f8e2a9b701"
down_revision: Union[str, Sequence[str], None] = "8b1d4e6c9a2f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "contact_discovery_attempts" not in existing_tables:
        op.create_table(
            "contact_discovery_attempts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("buyer_id", sa.Integer(), sa.ForeignKey("buyers.id"), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), sa.ForeignKey("vehicle_requests.id"), nullable=False),
            sa.Column("dealer_id", sa.Integer(), sa.ForeignKey("dealers.id"), nullable=False),
            sa.Column("discovery_channel", sa.String(), nullable=False, server_default="page_scan"),
            sa.Column("status", sa.String(), nullable=False, server_default="running"),
            sa.Column("entry_url", sa.String(), nullable=True),
            sa.Column("final_url", sa.String(), nullable=True),
            sa.Column("chat_widget_origin", sa.String(), nullable=True),
            sa.Column("contact_point_id", sa.Integer(), sa.ForeignKey("dealer_contact_points.id"), nullable=True),
            sa.Column("failure_reason", sa.String(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("finished_at", sa.DateTime(), nullable=True),
            sa.Column("artifact_bundle_id", sa.String(), nullable=True),
            sa.Column("policy_decision_id", sa.String(), nullable=True),
            sa.Column("bootstrap_status", sa.String(), nullable=True),
            sa.Column("bootstrap_decision_reason", sa.String(), nullable=True),
            sa.Column("trust_score", sa.Float(), nullable=True),
            sa.Column("trust_reasons_json", sa.JSON(), nullable=True),
            sa.Column("metrics_json", sa.JSON(), nullable=True),
        )
        op.create_index("ix_contact_discovery_attempts_buyer_id", "contact_discovery_attempts", ["buyer_id"], unique=False)
        op.create_index(
            "ix_contact_discovery_attempts_vehicle_request_id",
            "contact_discovery_attempts",
            ["vehicle_request_id"],
            unique=False,
        )
        op.create_index("ix_contact_discovery_attempts_dealer_id", "contact_discovery_attempts", ["dealer_id"], unique=False)

    if "webchat_transcripts" not in existing_tables:
        op.create_table(
            "webchat_transcripts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "contact_discovery_attempt_id",
                sa.Integer(),
                sa.ForeignKey("contact_discovery_attempts.id"),
                nullable=False,
            ),
            sa.Column("conversation_role", sa.String(), nullable=False),
            sa.Column("sequence_no", sa.Integer(), nullable=False),
            sa.Column("message_text", sa.Text(), nullable=False),
            sa.Column("message_timestamp", sa.DateTime(), nullable=True),
            sa.Column("extracted_emails_json", sa.JSON(), nullable=True),
            sa.Column("raw_html_excerpt", sa.Text(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index(
            "ix_webchat_transcripts_contact_discovery_attempt_id",
            "webchat_transcripts",
            ["contact_discovery_attempt_id"],
            unique=False,
        )

    if "contact_evidence" in existing_tables:
        evidence_columns = _existing_columns(inspector, "contact_evidence")
        with op.batch_alter_table("contact_evidence") as batch_op:
            if "contact_discovery_attempt_id" not in evidence_columns:
                batch_op.add_column(
                    sa.Column(
                        "contact_discovery_attempt_id",
                        sa.Integer(),
                        sa.ForeignKey(
                            "contact_discovery_attempts.id",
                            name="fk_contact_evidence_contact_discovery_attempt_id",
                        ),
                        nullable=True,
                    )
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "contact_evidence" in existing_tables:
        evidence_columns = _existing_columns(inspector, "contact_evidence")
        with op.batch_alter_table("contact_evidence") as batch_op:
            if "contact_discovery_attempt_id" in evidence_columns:
                batch_op.drop_column("contact_discovery_attempt_id")

    if "webchat_transcripts" in existing_tables:
        op.drop_index(
            "ix_webchat_transcripts_contact_discovery_attempt_id",
            table_name="webchat_transcripts",
        )
        op.drop_table("webchat_transcripts")

    if "contact_discovery_attempts" in existing_tables:
        op.drop_index("ix_contact_discovery_attempts_dealer_id", table_name="contact_discovery_attempts")
        op.drop_index("ix_contact_discovery_attempts_vehicle_request_id", table_name="contact_discovery_attempts")
        op.drop_index("ix_contact_discovery_attempts_buyer_id", table_name="contact_discovery_attempts")
        op.drop_table("contact_discovery_attempts")
