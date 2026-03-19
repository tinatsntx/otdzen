"""Add SendGrid messaging persistence and inbound metadata

Revision ID: b8e7d2f1c4a6
Revises: 2d7cf4f5b2b1
Create Date: 2026-03-19 11:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b8e7d2f1c4a6"
down_revision: Union[str, Sequence[str], None] = "2d7cf4f5b2b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("external_thread_key", sa.String(), nullable=True))

    op.add_column("messages", sa.Column("provider", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("provider_message_id", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("internet_message_id", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("body_html", sa.Text(), nullable=True))
    op.add_column("messages", sa.Column("references_raw", sa.Text(), nullable=True))
    op.add_column("messages", sa.Column("raw_payload_path", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("delivery_status", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("parse_status", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("imap_uid", sa.String(), nullable=True))

    op.create_index("ix_messages_provider_message_id", "messages", ["provider_message_id"], unique=False)
    op.create_index("ix_messages_internet_message_id", "messages", ["internet_message_id"], unique=False)
    op.create_index("ix_messages_imap_uid", "messages", ["imap_uid"], unique=False)

    op.create_table(
        "email_delivery_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("provider_event_id", sa.String(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_email_delivery_events_id"), "email_delivery_events", ["id"], unique=False)
    op.create_index("ix_email_delivery_events_message_id", "email_delivery_events", ["message_id"], unique=False)
    op.create_index(
        "ix_email_delivery_events_provider_event_id",
        "email_delivery_events",
        ["provider_event_id"],
        unique=False,
    )

    op.create_table(
        "message_attachments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("artifact_id", sa.String(), nullable=True),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["artifact_id"], ["artifacts.id"]),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_message_attachments_id"), "message_attachments", ["id"], unique=False)
    op.create_index("ix_message_attachments_message_id", "message_attachments", ["message_id"], unique=False)

    op.execute("UPDATE messages SET provider = 'unknown' WHERE provider IS NULL")
    op.execute(
        "UPDATE messages SET delivery_status = CASE "
        "WHEN sent_at IS NOT NULL THEN 'sent' "
        "WHEN received_at IS NOT NULL THEN 'received' "
        "ELSE 'draft' END "
        "WHERE delivery_status IS NULL"
    )
    op.execute(
        "UPDATE messages SET parse_status = CASE "
        "WHEN received_at IS NOT NULL THEN 'queued' "
        "ELSE 'pending' END "
        "WHERE parse_status IS NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_message_attachments_message_id", table_name="message_attachments")
    op.drop_index(op.f("ix_message_attachments_id"), table_name="message_attachments")
    op.drop_table("message_attachments")

    op.drop_index("ix_email_delivery_events_provider_event_id", table_name="email_delivery_events")
    op.drop_index("ix_email_delivery_events_message_id", table_name="email_delivery_events")
    op.drop_index(op.f("ix_email_delivery_events_id"), table_name="email_delivery_events")
    op.drop_table("email_delivery_events")

    op.drop_index("ix_messages_imap_uid", table_name="messages")
    op.drop_index("ix_messages_internet_message_id", table_name="messages")
    op.drop_index("ix_messages_provider_message_id", table_name="messages")
    op.drop_column("messages", "imap_uid")
    op.drop_column("messages", "parse_status")
    op.drop_column("messages", "delivery_status")
    op.drop_column("messages", "raw_payload_path")
    op.drop_column("messages", "references_raw")
    op.drop_column("messages", "body_html")
    op.drop_column("messages", "internet_message_id")
    op.drop_column("messages", "provider_message_id")
    op.drop_column("messages", "provider")

    op.drop_column("conversations", "external_thread_key")
