"""Add buyer SMS opt-in evidence

Revision ID: e2a4b9c7d8f1
Revises: c4f8e2a9b701
Create Date: 2026-04-21 18:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2a4b9c7d8f1"
down_revision: Union[str, Sequence[str], None] = "c4f8e2a9b701"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "buyers" in existing_tables:
        buyer_columns = _existing_columns(inspector, "buyers")
        with op.batch_alter_table("buyers") as batch_op:
            if "sms_opt_in" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in", sa.Boolean(), nullable=False, server_default=sa.false()))
            if "sms_opt_in_text_version" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in_text_version", sa.String(), nullable=True))
            if "sms_opt_in_text" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in_text", sa.Text(), nullable=True))
            if "sms_opt_in_timestamp" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in_timestamp", sa.DateTime(), nullable=True))
            if "sms_opt_in_source_path" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in_source_path", sa.String(), nullable=True))
            if "sms_opt_in_ip" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in_ip", sa.String(), nullable=True))
            if "sms_opt_in_user_agent" not in buyer_columns:
                batch_op.add_column(sa.Column("sms_opt_in_user_agent", sa.String(), nullable=True))

    if "vehicle_requests" in existing_tables:
        request_columns = _existing_columns(inspector, "vehicle_requests")
        with op.batch_alter_table("vehicle_requests") as batch_op:
            if "buyer_sms_phone" not in request_columns:
                batch_op.add_column(sa.Column("buyer_sms_phone", sa.String(), nullable=True))
            if "sms_opt_in" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in", sa.Boolean(), nullable=False, server_default=sa.false()))
            if "sms_opt_in_text_version" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in_text_version", sa.String(), nullable=True))
            if "sms_opt_in_text" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in_text", sa.Text(), nullable=True))
            if "sms_opt_in_timestamp" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in_timestamp", sa.DateTime(), nullable=True))
            if "sms_opt_in_source_path" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in_source_path", sa.String(), nullable=True))
            if "sms_opt_in_ip" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in_ip", sa.String(), nullable=True))
            if "sms_opt_in_user_agent" not in request_columns:
                batch_op.add_column(sa.Column("sms_opt_in_user_agent", sa.String(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "vehicle_requests" in existing_tables:
        request_columns = _existing_columns(inspector, "vehicle_requests")
        with op.batch_alter_table("vehicle_requests") as batch_op:
            for column_name in (
                "sms_opt_in_user_agent",
                "sms_opt_in_ip",
                "sms_opt_in_source_path",
                "sms_opt_in_timestamp",
                "sms_opt_in_text",
                "sms_opt_in_text_version",
                "sms_opt_in",
                "buyer_sms_phone",
            ):
                if column_name in request_columns:
                    batch_op.drop_column(column_name)

    if "buyers" in existing_tables:
        buyer_columns = _existing_columns(inspector, "buyers")
        with op.batch_alter_table("buyers") as batch_op:
            for column_name in (
                "sms_opt_in_user_agent",
                "sms_opt_in_ip",
                "sms_opt_in_source_path",
                "sms_opt_in_timestamp",
                "sms_opt_in_text",
                "sms_opt_in_text_version",
                "sms_opt_in",
            ):
                if column_name in buyer_columns:
                    batch_op.drop_column(column_name)
