"""Add autopilot activation payments

Revision ID: f7a6b5c4d3e2
Revises: b2c3d4e5f6a8
Create Date: 2026-06-07 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7a6b5c4d3e2"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "autopilot_activation_payments"


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, index_name: str, columns: list[str], *, unique: bool = False) -> None:
    if index_name in _existing_indexes(inspector, TABLE_NAME):
        return
    op.create_index(index_name, TABLE_NAME, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if TABLE_NAME not in _existing_tables(inspector):
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("activation_request_id", sa.Integer(), nullable=False),
            sa.Column("provider", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("mode", sa.String(), nullable=False),
            sa.Column("amount_cents", sa.Integer(), nullable=True),
            sa.Column("currency", sa.String(), nullable=False),
            sa.Column("beta_policy_version", sa.String(), nullable=False),
            sa.Column("idempotency_key", sa.String(), nullable=False),
            sa.Column("checkout_session_id", sa.String(), nullable=True),
            sa.Column("payment_intent_id", sa.String(), nullable=True),
            sa.Column("customer_id", sa.String(), nullable=True),
            sa.Column("checkout_url", sa.Text(), nullable=True),
            sa.Column("last_provider_event_id", sa.String(), nullable=True),
            sa.Column("provider_payload_summary_json", sa.JSON(), nullable=True),
            sa.Column("status_history_json", sa.JSON(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("checkout_created_at", sa.DateTime(), nullable=True),
            sa.Column("authorized_at", sa.DateTime(), nullable=True),
            sa.Column("paid_at", sa.DateTime(), nullable=True),
            sa.Column("refunded_at", sa.DateTime(), nullable=True),
            sa.Column("credit_issued_at", sa.DateTime(), nullable=True),
            sa.Column("expired_at", sa.DateTime(), nullable=True),
            sa.Column("failed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["activation_request_id"], ["autopilot_activation_requests.id"]),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("activation_request_id", name="uq_autopilot_activation_payments_activation"),
            sa.UniqueConstraint("idempotency_key", name="uq_autopilot_activation_payments_idempotency_key"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_activation_payments_id", ["id"], False),
        ("ix_autopilot_activation_payments_buyer_id", ["buyer_id"], False),
        ("ix_autopilot_activation_payments_vehicle_request_id", ["vehicle_request_id"], False),
        ("ix_autopilot_activation_payments_activation_request_id", ["activation_request_id"], False),
        ("ix_autopilot_activation_payments_provider", ["provider"], False),
        ("ix_autopilot_activation_payments_status", ["status"], False),
        ("ix_autopilot_activation_payments_mode", ["mode"], False),
        ("ix_autopilot_activation_payments_idempotency_key", ["idempotency_key"], False),
        ("ix_autopilot_activation_payments_checkout_session_id", ["checkout_session_id"], False),
        ("ix_autopilot_activation_payments_payment_intent_id", ["payment_intent_id"], False),
        ("ix_autopilot_activation_payments_customer_id", ["customer_id"], False),
        ("ix_autopilot_activation_payments_last_provider_event_id", ["last_provider_event_id"], False),
        ("ix_autopilot_activation_payments_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if TABLE_NAME in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_activation_payments_created_at",
            "ix_autopilot_activation_payments_last_provider_event_id",
            "ix_autopilot_activation_payments_customer_id",
            "ix_autopilot_activation_payments_payment_intent_id",
            "ix_autopilot_activation_payments_checkout_session_id",
            "ix_autopilot_activation_payments_idempotency_key",
            "ix_autopilot_activation_payments_mode",
            "ix_autopilot_activation_payments_status",
            "ix_autopilot_activation_payments_provider",
            "ix_autopilot_activation_payments_activation_request_id",
            "ix_autopilot_activation_payments_vehicle_request_id",
            "ix_autopilot_activation_payments_buyer_id",
            "ix_autopilot_activation_payments_id",
        ):
            if index_name in _existing_indexes(inspector, TABLE_NAME):
                op.drop_index(index_name, table_name=TABLE_NAME)
                inspector = sa.inspect(bind)
        op.drop_table(TABLE_NAME)
