"""Add purchases and entitlement usage

Revision ID: a7d4e9c2b6f1
Revises: 9c1e7a4b6d2f
Create Date: 2026-07-29 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7d4e9c2b6f1"
down_revision: Union[str, Sequence[str], None] = "9c1e7a4b6d2f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "purchases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
        sa.Column("package_id", sa.String(), nullable=False),
        sa.Column("package_catalog_version", sa.String(), nullable=False),
        sa.Column("package_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("scope_type", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("expected_provider_price_id", sa.String(), nullable=True),
        sa.Column("expected_livemode", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("entitlement_status", sa.String(), nullable=False),
        sa.Column("mode", sa.String(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("checkout_session_id", sa.String(), nullable=True),
        sa.Column("payment_intent_id", sa.String(), nullable=True),
        sa.Column("customer_id", sa.String(), nullable=True),
        sa.Column("checkout_url", sa.Text(), nullable=True),
        sa.Column("provider_payload_summary_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("checkout_created_at", sa.DateTime(), nullable=True),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
        sa.Column("refunded_at", sa.DateTime(), nullable=True),
        sa.Column("expired_at", sa.DateTime(), nullable=True),
        sa.Column("failed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "buyer_id",
            "idempotency_key",
            name="uq_purchases_buyer_idempotency_key",
        ),
        sa.UniqueConstraint(
            "provider",
            "checkout_session_id",
            name="uq_purchases_provider_checkout_session",
        ),
        sa.UniqueConstraint(
            "provider",
            "payment_intent_id",
            name="uq_purchases_provider_payment_intent",
        ),
    )
    op.create_index("ix_purchases_id", "purchases", ["id"], unique=False)
    op.create_index(
        "ix_purchases_buyer_id",
        "purchases",
        ["buyer_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_vehicle_request_id",
        "purchases",
        ["vehicle_request_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_package_id",
        "purchases",
        ["package_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_scope_type",
        "purchases",
        ["scope_type"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_provider",
        "purchases",
        ["provider"],
        unique=False,
    )
    op.create_index("ix_purchases_status", "purchases", ["status"], unique=False)
    op.create_index(
        "ix_purchases_entitlement_status",
        "purchases",
        ["entitlement_status"],
        unique=False,
    )
    op.create_index("ix_purchases_mode", "purchases", ["mode"], unique=False)
    op.create_index(
        "ix_purchases_expected_provider_price_id",
        "purchases",
        ["expected_provider_price_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_checkout_session_id",
        "purchases",
        ["checkout_session_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_payment_intent_id",
        "purchases",
        ["payment_intent_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_customer_id",
        "purchases",
        ["customer_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_created_at",
        "purchases",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_purchases_buyer_package_status",
        "purchases",
        ["buyer_id", "package_id", "status"],
        unique=False,
    )

    op.create_table(
        "purchase_provider_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("purchase_id", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("payload_summary_json", sa.JSON(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "event_id",
            name="uq_purchase_provider_events_provider_event",
        ),
    )
    op.create_index(
        "ix_purchase_provider_events_id",
        "purchase_provider_events",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_provider_events_purchase_id",
        "purchase_provider_events",
        ["purchase_id"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_provider_events_provider",
        "purchase_provider_events",
        ["provider"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_provider_events_event_type",
        "purchase_provider_events",
        ["event_type"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_provider_events_status",
        "purchase_provider_events",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_provider_events_created_at",
        "purchase_provider_events",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_provider_events_purchase_type",
        "purchase_provider_events",
        ["purchase_id", "event_type"],
        unique=False,
    )

    op.create_table(
        "entitlement_usages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("purchase_id", sa.Integer(), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
        sa.Column("capability", sa.String(), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("resource_type", sa.String(), nullable=True),
        sa.Column("resource_id", sa.String(), nullable=True),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"]),
        sa.ForeignKeyConstraint(
            ["vehicle_request_id"],
            ["vehicle_requests.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "purchase_id",
            "idempotency_key",
            name="uq_entitlement_usages_purchase_idempotency",
        ),
    )
    op.create_index(
        "ix_entitlement_usages_id",
        "entitlement_usages",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_purchase_id",
        "entitlement_usages",
        ["purchase_id"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_buyer_id",
        "entitlement_usages",
        ["buyer_id"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_vehicle_request_id",
        "entitlement_usages",
        ["vehicle_request_id"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_capability",
        "entitlement_usages",
        ["capability"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_resource_type",
        "entitlement_usages",
        ["resource_type"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_resource_id",
        "entitlement_usages",
        ["resource_id"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_created_at",
        "entitlement_usages",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_purchase_capability",
        "entitlement_usages",
        ["purchase_id", "capability"],
        unique=False,
    )
    op.create_index(
        "ix_entitlement_usages_buyer_request",
        "entitlement_usages",
        ["buyer_id", "vehicle_request_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_entitlement_usages_buyer_request",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_purchase_capability",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_created_at",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_resource_id",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_resource_type",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_capability",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_vehicle_request_id",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_buyer_id",
        table_name="entitlement_usages",
    )
    op.drop_index(
        "ix_entitlement_usages_purchase_id",
        table_name="entitlement_usages",
    )
    op.drop_index("ix_entitlement_usages_id", table_name="entitlement_usages")
    op.drop_table("entitlement_usages")

    op.drop_index(
        "ix_purchase_provider_events_purchase_type",
        table_name="purchase_provider_events",
    )
    op.drop_index(
        "ix_purchase_provider_events_created_at",
        table_name="purchase_provider_events",
    )
    op.drop_index(
        "ix_purchase_provider_events_status",
        table_name="purchase_provider_events",
    )
    op.drop_index(
        "ix_purchase_provider_events_event_type",
        table_name="purchase_provider_events",
    )
    op.drop_index(
        "ix_purchase_provider_events_provider",
        table_name="purchase_provider_events",
    )
    op.drop_index(
        "ix_purchase_provider_events_purchase_id",
        table_name="purchase_provider_events",
    )
    op.drop_index(
        "ix_purchase_provider_events_id",
        table_name="purchase_provider_events",
    )
    op.drop_table("purchase_provider_events")

    op.drop_index(
        "ix_purchases_buyer_package_status",
        table_name="purchases",
    )
    op.drop_index("ix_purchases_created_at", table_name="purchases")
    op.drop_index("ix_purchases_customer_id", table_name="purchases")
    op.drop_index("ix_purchases_payment_intent_id", table_name="purchases")
    op.drop_index("ix_purchases_checkout_session_id", table_name="purchases")
    op.drop_index(
        "ix_purchases_expected_provider_price_id",
        table_name="purchases",
    )
    op.drop_index("ix_purchases_mode", table_name="purchases")
    op.drop_index("ix_purchases_entitlement_status", table_name="purchases")
    op.drop_index("ix_purchases_status", table_name="purchases")
    op.drop_index("ix_purchases_provider", table_name="purchases")
    op.drop_index("ix_purchases_scope_type", table_name="purchases")
    op.drop_index("ix_purchases_package_id", table_name="purchases")
    op.drop_index("ix_purchases_vehicle_request_id", table_name="purchases")
    op.drop_index("ix_purchases_buyer_id", table_name="purchases")
    op.drop_index("ix_purchases_id", table_name="purchases")
    op.drop_table("purchases")
