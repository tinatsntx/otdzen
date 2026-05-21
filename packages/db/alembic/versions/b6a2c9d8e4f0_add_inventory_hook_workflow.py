"""Add inventory hook workflow

Revision ID: b6a2c9d8e4f0
Revises: af3c7e9d2b40
Create Date: 2026-05-21 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b6a2c9d8e4f0"
down_revision: Union[str, Sequence[str], None] = "af3c7e9d2b40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inventory_sources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(), nullable=False),
        sa.Column("provider_name", sa.String(), nullable=False),
        sa.Column("base_url", sa.String(), nullable=True),
        sa.Column("domain", sa.String(), nullable=True),
        sa.Column("terms_review_status", sa.String(), nullable=False),
        sa.Column("robots_status", sa.String(), nullable=False),
        sa.Column("rate_limit_policy_json", sa.JSON(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_inventory_sources_id"), "inventory_sources", ["id"], unique=False)
    op.create_index(op.f("ix_inventory_sources_domain"), "inventory_sources", ["domain"], unique=False)
    op.create_index(op.f("ix_inventory_sources_source_type"), "inventory_sources", ["source_type"], unique=False)

    op.create_table(
        "dealer_domain_policies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=True),
        sa.Column("domain", sa.String(), nullable=False),
        sa.Column("terms_review_status", sa.String(), nullable=False),
        sa.Column("robots_status", sa.String(), nullable=False),
        sa.Column("allowed_ingestion_methods", sa.JSON(), nullable=True),
        sa.Column("max_requests_per_hour", sa.Integer(), nullable=True),
        sa.Column("requires_manual_terms_review", sa.Boolean(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_dealer_domain_policies_id"), "dealer_domain_policies", ["id"], unique=False)
    op.create_index(op.f("ix_dealer_domain_policies_dealer_id"), "dealer_domain_policies", ["dealer_id"], unique=False)
    op.create_index(op.f("ix_dealer_domain_policies_domain"), "dealer_domain_policies", ["domain"], unique=False)

    op.create_table(
        "inventory_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=True),
        sa.Column("inventory_unit_id", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("source_url", sa.String(), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("freshness_hours", sa.Float(), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("make", sa.String(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("trim", sa.String(), nullable=True),
        sa.Column("condition", sa.String(), nullable=False),
        sa.Column("vin", sa.String(), nullable=True),
        sa.Column("stock_number", sa.String(), nullable=True),
        sa.Column("msrp", sa.Float(), nullable=True),
        sa.Column("advertised_price", sa.Float(), nullable=True),
        sa.Column("dealer_discount", sa.Float(), nullable=True),
        sa.Column("incentives_total", sa.Float(), nullable=True),
        sa.Column("doc_fee", sa.Float(), nullable=True),
        sa.Column("availability_status", sa.String(), nullable=False),
        sa.Column("exterior_color", sa.String(), nullable=True),
        sa.Column("interior_color", sa.String(), nullable=True),
        sa.Column("drivetrain", sa.String(), nullable=True),
        sa.Column("engine", sa.String(), nullable=True),
        sa.Column("transmission", sa.String(), nullable=True),
        sa.Column("raw_payload_json", sa.JSON(), nullable=True),
        sa.Column("extraction_confidence", sa.Float(), nullable=True),
        sa.Column("inventory_confidence_score", sa.Float(), nullable=True),
        sa.Column("conflict_flags_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.ForeignKeyConstraint(["inventory_unit_id"], ["inventory_units.id"]),
        sa.ForeignKeyConstraint(["source_id"], ["inventory_sources.id"]),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_inventory_snapshots_id"), "inventory_snapshots", ["id"], unique=False)
    op.create_index(op.f("ix_inventory_snapshots_vehicle_request_id"), "inventory_snapshots", ["vehicle_request_id"], unique=False)
    op.create_index(op.f("ix_inventory_snapshots_dealer_id"), "inventory_snapshots", ["dealer_id"], unique=False)
    op.create_index(op.f("ix_inventory_snapshots_inventory_unit_id"), "inventory_snapshots", ["inventory_unit_id"], unique=False)
    op.create_index(op.f("ix_inventory_snapshots_source_id"), "inventory_snapshots", ["source_id"], unique=False)
    op.create_index(op.f("ix_inventory_snapshots_vin"), "inventory_snapshots", ["vin"], unique=False)

    op.create_table(
        "market_comparable_sets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("target_inventory_snapshot_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(), nullable=False),
        sa.Column("radius_miles", sa.Integer(), nullable=True),
        sa.Column("comparable_count", sa.Integer(), nullable=True),
        sa.Column("dealer_count", sa.Integer(), nullable=True),
        sa.Column("median_advertised_price", sa.Float(), nullable=True),
        sa.Column("median_msrp", sa.Float(), nullable=True),
        sa.Column("median_discount_from_msrp", sa.Float(), nullable=True),
        sa.Column("target_price_gap", sa.Float(), nullable=True),
        sa.Column("target_discount_gap", sa.Float(), nullable=True),
        sa.Column("normalized_gap_basis", sa.String(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("exclusion_reasons_json", sa.JSON(), nullable=True),
        sa.Column("raw_comparables_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["source_id"], ["inventory_sources.id"]),
        sa.ForeignKeyConstraint(["target_inventory_snapshot_id"], ["inventory_snapshots.id"]),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_market_comparable_sets_id"), "market_comparable_sets", ["id"], unique=False)
    op.create_index(op.f("ix_market_comparable_sets_vehicle_request_id"), "market_comparable_sets", ["vehicle_request_id"], unique=False)
    op.create_index(op.f("ix_market_comparable_sets_target_inventory_snapshot_id"), "market_comparable_sets", ["target_inventory_snapshot_id"], unique=False)
    op.create_index(op.f("ix_market_comparable_sets_source_id"), "market_comparable_sets", ["source_id"], unique=False)

    op.create_table(
        "sourcing_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_plan_json", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_sourcing_jobs_id"), "sourcing_jobs", ["id"], unique=False)
    op.create_index(op.f("ix_sourcing_jobs_vehicle_request_id"), "sourcing_jobs", ["vehicle_request_id"], unique=False)
    op.create_index(op.f("ix_sourcing_jobs_status"), "sourcing_jobs", ["status"], unique=False)

    op.create_table(
        "outreach_hooks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
        sa.Column("dealer_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("inventory_snapshot_id", sa.Integer(), nullable=True),
        sa.Column("market_comparable_set_id", sa.Integer(), nullable=True),
        sa.Column("hook_type", sa.String(), nullable=False),
        sa.Column("claim_level", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=True),
        sa.Column("policy_decision_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
        sa.ForeignKeyConstraint(["inventory_snapshot_id"], ["inventory_snapshots.id"]),
        sa.ForeignKeyConstraint(["market_comparable_set_id"], ["market_comparable_sets.id"]),
        sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_outreach_hooks_id"), "outreach_hooks", ["id"], unique=False)
    op.create_index(op.f("ix_outreach_hooks_vehicle_request_id"), "outreach_hooks", ["vehicle_request_id"], unique=False)
    op.create_index(op.f("ix_outreach_hooks_dealer_id"), "outreach_hooks", ["dealer_id"], unique=False)
    op.create_index(op.f("ix_outreach_hooks_conversation_id"), "outreach_hooks", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_outreach_hooks_inventory_snapshot_id"), "outreach_hooks", ["inventory_snapshot_id"], unique=False)
    op.create_index(op.f("ix_outreach_hooks_market_comparable_set_id"), "outreach_hooks", ["market_comparable_set_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_outreach_hooks_market_comparable_set_id"), table_name="outreach_hooks")
    op.drop_index(op.f("ix_outreach_hooks_inventory_snapshot_id"), table_name="outreach_hooks")
    op.drop_index(op.f("ix_outreach_hooks_conversation_id"), table_name="outreach_hooks")
    op.drop_index(op.f("ix_outreach_hooks_dealer_id"), table_name="outreach_hooks")
    op.drop_index(op.f("ix_outreach_hooks_vehicle_request_id"), table_name="outreach_hooks")
    op.drop_index(op.f("ix_outreach_hooks_id"), table_name="outreach_hooks")
    op.drop_table("outreach_hooks")
    op.drop_index(op.f("ix_sourcing_jobs_status"), table_name="sourcing_jobs")
    op.drop_index(op.f("ix_sourcing_jobs_vehicle_request_id"), table_name="sourcing_jobs")
    op.drop_index(op.f("ix_sourcing_jobs_id"), table_name="sourcing_jobs")
    op.drop_table("sourcing_jobs")
    op.drop_index(op.f("ix_market_comparable_sets_source_id"), table_name="market_comparable_sets")
    op.drop_index(op.f("ix_market_comparable_sets_target_inventory_snapshot_id"), table_name="market_comparable_sets")
    op.drop_index(op.f("ix_market_comparable_sets_vehicle_request_id"), table_name="market_comparable_sets")
    op.drop_index(op.f("ix_market_comparable_sets_id"), table_name="market_comparable_sets")
    op.drop_table("market_comparable_sets")
    op.drop_index(op.f("ix_inventory_snapshots_vin"), table_name="inventory_snapshots")
    op.drop_index(op.f("ix_inventory_snapshots_source_id"), table_name="inventory_snapshots")
    op.drop_index(op.f("ix_inventory_snapshots_inventory_unit_id"), table_name="inventory_snapshots")
    op.drop_index(op.f("ix_inventory_snapshots_dealer_id"), table_name="inventory_snapshots")
    op.drop_index(op.f("ix_inventory_snapshots_vehicle_request_id"), table_name="inventory_snapshots")
    op.drop_index(op.f("ix_inventory_snapshots_id"), table_name="inventory_snapshots")
    op.drop_table("inventory_snapshots")
    op.drop_index(op.f("ix_dealer_domain_policies_domain"), table_name="dealer_domain_policies")
    op.drop_index(op.f("ix_dealer_domain_policies_dealer_id"), table_name="dealer_domain_policies")
    op.drop_index(op.f("ix_dealer_domain_policies_id"), table_name="dealer_domain_policies")
    op.drop_table("dealer_domain_policies")
    op.drop_index(op.f("ix_inventory_sources_source_type"), table_name="inventory_sources")
    op.drop_index(op.f("ix_inventory_sources_domain"), table_name="inventory_sources")
    op.drop_index(op.f("ix_inventory_sources_id"), table_name="inventory_sources")
    op.drop_table("inventory_sources")
