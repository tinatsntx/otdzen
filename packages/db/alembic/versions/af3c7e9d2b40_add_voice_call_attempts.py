"""Add voice call attempts

Revision ID: af3c7e9d2b40
Revises: e2a4b9c7d8f1
Create Date: 2026-04-22 14:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "af3c7e9d2b40"
down_revision: Union[str, Sequence[str], None] = "e2a4b9c7d8f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table_name)}


def _existing_indexes(inspector, table_name: str) -> set[str]:
    return {index["name"] for index in inspector.get_indexes(table_name) if index.get("name")}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "dealers" in existing_tables:
        dealer_columns = _existing_columns(inspector, "dealers")
        with op.batch_alter_table("dealers") as batch_op:
            if "do_not_call" not in dealer_columns:
                batch_op.add_column(sa.Column("do_not_call", sa.Boolean(), nullable=False, server_default=sa.false()))
            if "suppress_voice" not in dealer_columns:
                batch_op.add_column(sa.Column("suppress_voice", sa.Boolean(), nullable=False, server_default=sa.false()))
            if "voice_suppression_reason" not in dealer_columns:
                batch_op.add_column(sa.Column("voice_suppression_reason", sa.String(), nullable=True))
            if "voice_suppression_source" not in dealer_columns:
                batch_op.add_column(sa.Column("voice_suppression_source", sa.String(), nullable=True))
            if "voice_suppressed_at" not in dealer_columns:
                batch_op.add_column(sa.Column("voice_suppressed_at", sa.DateTime(), nullable=True))

    if "voice_call_attempts" not in existing_tables:
        op.create_table(
            "voice_call_attempts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("conversation_id", sa.Integer(), nullable=True),
            sa.Column("dealer_id", sa.Integer(), nullable=True),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("twilio_call_sid", sa.String(), nullable=True),
            sa.Column("parent_call_sid", sa.String(), nullable=True),
            sa.Column("target_phone", sa.String(), nullable=False),
            sa.Column("from_phone", sa.String(), nullable=False),
            sa.Column("direction", sa.String(), nullable=False, server_default="outbound"),
            sa.Column("provider", sa.String(), nullable=False, server_default="twilio_voice"),
            sa.Column("status", sa.String(), nullable=False, server_default="created"),
            sa.Column("call_result", sa.String(), nullable=True),
            sa.Column("answered_by", sa.String(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("answered_at", sa.DateTime(), nullable=True),
            sa.Column("ended_at", sa.DateTime(), nullable=True),
            sa.Column("duration_seconds", sa.Integer(), nullable=True),
            sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("purpose", sa.String(), nullable=False, server_default="contact_acquisition"),
            sa.Column("transcript_text", sa.Text(), nullable=True),
            sa.Column("structured_result_json", sa.JSON(), nullable=True),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("do_not_call_requested_at", sa.DateTime(), nullable=True),
            sa.Column("followup_channel", sa.String(), nullable=True),
            sa.Column("followup_contact_name", sa.String(), nullable=True),
            sa.Column("followup_contact_email", sa.String(), nullable=True),
            sa.Column("followup_contact_phone", sa.String(), nullable=True),
            sa.Column("stock_number", sa.String(), nullable=True),
            sa.Column("vin", sa.String(), nullable=True),
            sa.Column("raw_event_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
            sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "voice_call_attempts" in existing_tables:
        indexes = _existing_indexes(inspector, "voice_call_attempts")
        for index_name, columns, unique in (
            ("ix_voice_call_attempts_conversation_id", ["conversation_id"], False),
            ("ix_voice_call_attempts_dealer_id", ["dealer_id"], False),
            ("ix_voice_call_attempts_vehicle_request_id", ["vehicle_request_id"], False),
            ("ix_voice_call_attempts_twilio_call_sid", ["twilio_call_sid"], True),
            ("ix_voice_call_attempts_parent_call_sid", ["parent_call_sid"], False),
            ("ix_voice_call_attempts_status", ["status"], False),
            ("ix_voice_call_attempts_call_result", ["call_result"], False),
        ):
            if index_name not in indexes:
                op.create_index(index_name, "voice_call_attempts", columns, unique=unique)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "voice_call_attempts" in existing_tables:
        indexes = _existing_indexes(inspector, "voice_call_attempts")
        for index_name in (
            "ix_voice_call_attempts_call_result",
            "ix_voice_call_attempts_status",
            "ix_voice_call_attempts_parent_call_sid",
            "ix_voice_call_attempts_twilio_call_sid",
            "ix_voice_call_attempts_vehicle_request_id",
            "ix_voice_call_attempts_dealer_id",
            "ix_voice_call_attempts_conversation_id",
        ):
            if index_name in indexes:
                op.drop_index(index_name, table_name="voice_call_attempts")
        op.drop_table("voice_call_attempts")

    if "dealers" in existing_tables:
        dealer_columns = _existing_columns(inspector, "dealers")
        with op.batch_alter_table("dealers") as batch_op:
            for column_name in (
                "voice_suppressed_at",
                "voice_suppression_source",
                "voice_suppression_reason",
                "suppress_voice",
                "do_not_call",
            ):
                if column_name in dealer_columns:
                    batch_op.drop_column(column_name)
