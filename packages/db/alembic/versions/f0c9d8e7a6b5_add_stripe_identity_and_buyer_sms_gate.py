"""Add Stripe Identity and buyer SMS gate tables

Revision ID: f0c9d8e7a6b5
Revises: a8b7c6d5e4f3
Create Date: 2026-06-08 09:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f0c9d8e7a6b5"
down_revision: Union[str, Sequence[str], None] = "a8b7c6d5e4f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


IDENTITY_TABLE = "buyer_identity_verifications"
CONTACT_TABLE = "buyer_contact_methods"
CONSENT_TABLE = "buyer_communication_consents"
SMS_TABLE = "sms_messages"


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str], *, unique: bool = False) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)

    if IDENTITY_TABLE not in tables:
        op.create_table(
            IDENTITY_TABLE,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("provider", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("stripe_verification_session_id", sa.String(), nullable=True),
            sa.Column("stripe_verification_flow_id", sa.String(), nullable=True),
            sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("verified_email_hash", sa.String(), nullable=True),
            sa.Column("verified_phone_hash", sa.String(), nullable=True),
            sa.Column("last_error_code", sa.String(), nullable=True),
            sa.Column("last_provider_event_id", sa.String(), nullable=True),
            sa.Column("provider_payload_summary_json", sa.JSON(), nullable=True),
            sa.Column("status_history_json", sa.JSON(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("verified_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("buyer_id", "vehicle_request_id", name="uq_buyer_identity_verifications_buyer_request"),
            sa.UniqueConstraint("stripe_verification_session_id", name="uq_buyer_identity_verifications_stripe_session"),
        )

    if CONTACT_TABLE not in tables:
        op.create_table(
            CONTACT_TABLE,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("contact_type", sa.String(), nullable=False),
            sa.Column("value_hash", sa.String(), nullable=False),
            sa.Column("value_last4", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("verified_source", sa.String(), nullable=True),
            sa.Column("verified_at", sa.DateTime(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("buyer_id", "contact_type", "value_hash", name="uq_buyer_contact_methods_buyer_type_hash"),
        )

    if CONSENT_TABLE not in tables:
        op.create_table(
            CONSENT_TABLE,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("contact_method_id", sa.Integer(), nullable=True),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("purpose", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("consent_text_version", sa.String(), nullable=True),
            sa.Column("consent_text", sa.Text(), nullable=True),
            sa.Column("source", sa.String(), nullable=True),
            sa.Column("source_path", sa.String(), nullable=True),
            sa.Column("ip_address", sa.String(), nullable=True),
            sa.Column("user_agent", sa.String(), nullable=True),
            sa.Column("consented_at", sa.DateTime(), nullable=True),
            sa.Column("declined_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.ForeignKeyConstraint(["contact_method_id"], ["buyer_contact_methods.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "buyer_id",
                "vehicle_request_id",
                "channel",
                "purpose",
                name="uq_buyer_communication_consents_buyer_request_channel_purpose",
            ),
        )

    if SMS_TABLE not in tables:
        op.create_table(
            SMS_TABLE,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=True),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("contact_method_id", sa.Integer(), nullable=True),
            sa.Column("provider", sa.String(), nullable=False),
            sa.Column("provider_message_id", sa.String(), nullable=True),
            sa.Column("direction", sa.String(), nullable=False),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("from_hash", sa.String(), nullable=True),
            sa.Column("from_last4", sa.String(), nullable=True),
            sa.Column("to_hash", sa.String(), nullable=True),
            sa.Column("to_last4", sa.String(), nullable=True),
            sa.Column("body_template_key", sa.String(), nullable=True),
            sa.Column("body_redacted", sa.Text(), nullable=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("failure_code", sa.String(), nullable=True),
            sa.Column("raw_payload_summary_json", sa.JSON(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("sent_at", sa.DateTime(), nullable=True),
            sa.Column("received_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.ForeignKeyConstraint(["contact_method_id"], ["buyer_contact_methods.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("provider_message_id", name="uq_sms_messages_provider_message_id"),
        )

    inspector = sa.inspect(bind)
    for table_name, index_name, columns in (
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_id", ["id"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_buyer_id", ["buyer_id"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_vehicle_request_id", ["vehicle_request_id"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_status", ["status"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_stripe_verification_session_id", ["stripe_verification_session_id"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_stripe_verification_flow_id", ["stripe_verification_flow_id"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_last_provider_event_id", ["last_provider_event_id"]),
        (IDENTITY_TABLE, "ix_buyer_identity_verifications_created_at", ["created_at"]),
        (CONTACT_TABLE, "ix_buyer_contact_methods_id", ["id"]),
        (CONTACT_TABLE, "ix_buyer_contact_methods_buyer_id", ["buyer_id"]),
        (CONTACT_TABLE, "ix_buyer_contact_methods_vehicle_request_id", ["vehicle_request_id"]),
        (CONTACT_TABLE, "ix_buyer_contact_methods_contact_type", ["contact_type"]),
        (CONTACT_TABLE, "ix_buyer_contact_methods_value_hash", ["value_hash"]),
        (CONTACT_TABLE, "ix_buyer_contact_methods_status", ["status"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_id", ["id"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_buyer_id", ["buyer_id"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_vehicle_request_id", ["vehicle_request_id"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_contact_method_id", ["contact_method_id"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_channel", ["channel"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_purpose", ["purpose"]),
        (CONSENT_TABLE, "ix_buyer_communication_consents_status", ["status"]),
        (SMS_TABLE, "ix_sms_messages_id", ["id"]),
        (SMS_TABLE, "ix_sms_messages_buyer_id", ["buyer_id"]),
        (SMS_TABLE, "ix_sms_messages_vehicle_request_id", ["vehicle_request_id"]),
        (SMS_TABLE, "ix_sms_messages_contact_method_id", ["contact_method_id"]),
        (SMS_TABLE, "ix_sms_messages_provider", ["provider"]),
        (SMS_TABLE, "ix_sms_messages_provider_message_id", ["provider_message_id"]),
        (SMS_TABLE, "ix_sms_messages_direction", ["direction"]),
        (SMS_TABLE, "ix_sms_messages_channel", ["channel"]),
        (SMS_TABLE, "ix_sms_messages_status", ["status"]),
        (SMS_TABLE, "ix_sms_messages_buyer_request_direction", ["buyer_id", "vehicle_request_id", "direction"]),
    ):
        _create_index_if_missing(inspector, table_name, index_name, columns)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    for table_name in (SMS_TABLE, CONSENT_TABLE, CONTACT_TABLE, IDENTITY_TABLE):
        if table_name in tables:
            op.drop_table(table_name)
