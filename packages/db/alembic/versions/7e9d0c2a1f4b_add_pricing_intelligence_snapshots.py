"""Add pricing intelligence snapshots and split MSRP fields

Revision ID: 7e9d0c2a1f4b
Revises: 4c2a6b1d9e7f
Create Date: 2026-03-31 17:45:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7e9d0c2a1f4b"
down_revision: Union[str, Sequence[str], None] = "4c2a6b1d9e7f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "official_source_refs" not in existing_tables:
        op.create_table(
            "official_source_refs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("source_category", sa.String(), nullable=False),
            sa.Column("authority_name", sa.String(), nullable=False),
            sa.Column("source_url", sa.String(), nullable=False),
            sa.Column("source_title", sa.String(), nullable=False),
            sa.Column("jurisdiction", sa.String(), nullable=True),
            sa.Column("effective_from", sa.String(), nullable=True),
            sa.Column("effective_to", sa.String(), nullable=True),
            sa.Column("last_verified_at", sa.DateTime(), nullable=True),
            sa.Column("notes", sa.String(), nullable=True),
        )

    if "state_rule_versions" not in existing_tables:
        op.create_table(
            "state_rule_versions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("state_code", sa.String(), nullable=False),
            sa.Column("rule_type", sa.String(), nullable=False),
            sa.Column("version_label", sa.String(), nullable=False),
            sa.Column("rules_json", sa.JSON(), nullable=True),
            sa.Column("source_ref_ids_json", sa.JSON(), nullable=True),
            sa.Column("effective_from", sa.String(), nullable=True),
            sa.Column("effective_to", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "incentive_rule_versions" not in existing_tables:
        op.create_table(
            "incentive_rule_versions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("jurisdiction", sa.String(), nullable=False),
            sa.Column("incentive_type", sa.String(), nullable=False),
            sa.Column("program_name", sa.String(), nullable=False),
            sa.Column("rules_json", sa.JSON(), nullable=True),
            sa.Column("source_ref_ids_json", sa.JSON(), nullable=True),
            sa.Column("effective_from", sa.String(), nullable=True),
            sa.Column("effective_to", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "vehicle_identity_snapshots" not in existing_tables:
        op.create_table(
            "vehicle_identity_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("vehicle_request_id", sa.Integer(), sa.ForeignKey("vehicle_requests.id"), nullable=True),
            sa.Column("inventory_unit_id", sa.Integer(), sa.ForeignKey("inventory_units.id"), nullable=True),
            sa.Column("vin", sa.String(), nullable=True),
            sa.Column("stock_number", sa.String(), nullable=True),
            sa.Column("year", sa.Integer(), nullable=True),
            sa.Column("make", sa.String(), nullable=True),
            sa.Column("model", sa.String(), nullable=True),
            sa.Column("trim_label", sa.String(), nullable=True),
            sa.Column("body_class", sa.String(), nullable=True),
            sa.Column("drivetrain", sa.String(), nullable=True),
            sa.Column("fuel_type", sa.String(), nullable=True),
            sa.Column("manufacturer_name", sa.String(), nullable=True),
            sa.Column("vpic_decoded", sa.Boolean(), nullable=True, server_default=sa.false()),
            sa.Column("vpic_payload_json", sa.JSON(), nullable=True),
            sa.Column("fueleconomy_vehicle_id", sa.String(), nullable=True),
            sa.Column("confidence", sa.String(), nullable=False, server_default="low"),
            sa.Column("unresolved_fields_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_vehicle_identity_snapshots_vin", "vehicle_identity_snapshots", ["vin"], unique=False)

    if "msrp_resolutions" not in existing_tables:
        op.create_table(
            "msrp_resolutions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "vehicle_identity_snapshot_id",
                sa.Integer(),
                sa.ForeignKey("vehicle_identity_snapshots.id"),
                nullable=True,
            ),
            sa.Column("base_msrp", sa.Float(), nullable=True),
            sa.Column("factory_options_total", sa.Float(), nullable=True),
            sa.Column("destination_charge", sa.Float(), nullable=True),
            sa.Column("monroney_total_price", sa.Float(), nullable=True),
            sa.Column("credit_program_msrp", sa.Float(), nullable=True),
            sa.Column("displayed_dealer_msrp", sa.Float(), nullable=True),
            sa.Column("source_rank", sa.Integer(), nullable=False, server_default="4"),
            sa.Column("source_type", sa.String(), nullable=False, server_default="trim_estimate"),
            sa.Column("vin_specific", sa.Boolean(), nullable=True, server_default=sa.false()),
            sa.Column("confidence", sa.String(), nullable=False, server_default="low"),
            sa.Column("mismatches_json", sa.JSON(), nullable=True),
            sa.Column("raw_source_refs_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "target_price_snapshots" not in existing_tables:
        op.create_table(
            "target_price_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("vehicle_request_id", sa.Integer(), sa.ForeignKey("vehicle_requests.id"), nullable=True),
            sa.Column("inventory_unit_id", sa.Integer(), sa.ForeignKey("inventory_units.id"), nullable=True),
            sa.Column("msrp_resolution_id", sa.Integer(), sa.ForeignKey("msrp_resolutions.id"), nullable=True),
            sa.Column("pricing_mode", sa.String(), nullable=False, server_default="provisional"),
            sa.Column("target_mode", sa.String(), nullable=False, server_default="provisional"),
            sa.Column("target_selling_price", sa.Float(), nullable=True),
            sa.Column("target_otd", sa.Float(), nullable=True),
            sa.Column("target_otd_low", sa.Float(), nullable=True),
            sa.Column("target_otd_high", sa.Float(), nullable=True),
            sa.Column("verified_oem_incentives_total", sa.Float(), nullable=True),
            sa.Column("conditional_incentives_total", sa.Float(), nullable=True),
            sa.Column("dealer_doc_fee_assumed", sa.Float(), nullable=True),
            sa.Column("title_fee", sa.Float(), nullable=True),
            sa.Column("registration_fee", sa.Float(), nullable=True),
            sa.Column("state_tax", sa.Float(), nullable=True),
            sa.Column("local_tax", sa.Float(), nullable=True),
            sa.Column("mandatory_non_tax_fees", sa.Float(), nullable=True),
            sa.Column("buyer_accepted_addons", sa.Float(), nullable=True),
            sa.Column("formula_version", sa.String(), nullable=False, server_default="pricing-v1"),
            sa.Column("confidence", sa.String(), nullable=False, server_default="low"),
            sa.Column("missing_inputs_json", sa.JSON(), nullable=True),
            sa.Column("source_refs_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    vehicle_request_columns = _existing_columns(inspector, "vehicle_requests")
    with op.batch_alter_table("vehicle_requests") as batch_op:
        if "registration_zip" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("registration_zip", sa.String(), nullable=True))
        if "registration_county" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("registration_county", sa.String(), nullable=True))
        if "registration_state" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("registration_state", sa.String(), nullable=True))
        if "walk_away_otd" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("walk_away_otd", sa.Float(), nullable=True))
        if "pricing_mode" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("pricing_mode", sa.String(), nullable=True))
        if "target_mode" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("target_mode", sa.String(), nullable=True))
        if "pricing_confidence" not in vehicle_request_columns:
            batch_op.add_column(sa.Column("pricing_confidence", sa.String(), nullable=True))

    inventory_columns = _existing_columns(inspector, "inventory_units")
    with op.batch_alter_table("inventory_units") as batch_op:
        for column_name in (
            "base_msrp",
            "factory_options_total",
            "destination_charge",
            "monroney_total_price",
            "credit_program_msrp",
            "displayed_dealer_msrp",
        ):
            if column_name not in inventory_columns:
                batch_op.add_column(sa.Column(column_name, sa.Float(), nullable=True))
        if "msrp_source_rank" not in inventory_columns:
            batch_op.add_column(sa.Column("msrp_source_rank", sa.Integer(), nullable=True))
        if "msrp_source_type" not in inventory_columns:
            batch_op.add_column(sa.Column("msrp_source_type", sa.String(), nullable=True))
        if "msrp_vin_specific" not in inventory_columns:
            batch_op.add_column(sa.Column("msrp_vin_specific", sa.Boolean(), nullable=True))
        if "msrp_confidence" not in inventory_columns:
            batch_op.add_column(sa.Column("msrp_confidence", sa.String(), nullable=True))
        if "msrp_last_verified_at" not in inventory_columns:
            batch_op.add_column(sa.Column("msrp_last_verified_at", sa.DateTime(), nullable=True))

    quote_columns = _existing_columns(inspector, "quotes")
    with op.batch_alter_table("quotes") as batch_op:
        if "clean_selling_price" not in quote_columns:
            batch_op.add_column(sa.Column("clean_selling_price", sa.Float(), nullable=True))
        if "conditional_rebates_total" not in quote_columns:
            batch_op.add_column(sa.Column("conditional_rebates_total", sa.Float(), nullable=True))
        if "source_ranked_msrp_resolution_id" not in quote_columns:
            batch_op.add_column(sa.Column("source_ranked_msrp_resolution_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                "fk_quotes_source_ranked_msrp_resolution_id",
                "msrp_resolutions",
                ["source_ranked_msrp_resolution_id"],
                ["id"],
            )
        if "vehicle_identity_snapshot_id" not in quote_columns:
            batch_op.add_column(sa.Column("vehicle_identity_snapshot_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                "fk_quotes_vehicle_identity_snapshot_id",
                "vehicle_identity_snapshots",
                ["vehicle_identity_snapshot_id"],
                ["id"],
            )
        if "target_price_snapshot_id" not in quote_columns:
            batch_op.add_column(sa.Column("target_price_snapshot_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                "fk_quotes_target_price_snapshot_id",
                "target_price_snapshots",
                ["target_price_snapshot_id"],
                ["id"],
            )
        if "comparability_status" not in quote_columns:
            batch_op.add_column(sa.Column("comparability_status", sa.String(), nullable=True))
        if "non_comparable_reason_codes_json" not in quote_columns:
            batch_op.add_column(sa.Column("non_comparable_reason_codes_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "quotes" in existing_tables:
        quote_columns = _existing_columns(inspector, "quotes")
        with op.batch_alter_table("quotes") as batch_op:
            if "non_comparable_reason_codes_json" in quote_columns:
                batch_op.drop_column("non_comparable_reason_codes_json")
            if "comparability_status" in quote_columns:
                batch_op.drop_column("comparability_status")
            if "target_price_snapshot_id" in quote_columns:
                batch_op.drop_constraint("fk_quotes_target_price_snapshot_id", type_="foreignkey")
                batch_op.drop_column("target_price_snapshot_id")
            if "vehicle_identity_snapshot_id" in quote_columns:
                batch_op.drop_constraint("fk_quotes_vehicle_identity_snapshot_id", type_="foreignkey")
                batch_op.drop_column("vehicle_identity_snapshot_id")
            if "source_ranked_msrp_resolution_id" in quote_columns:
                batch_op.drop_constraint("fk_quotes_source_ranked_msrp_resolution_id", type_="foreignkey")
                batch_op.drop_column("source_ranked_msrp_resolution_id")
            if "conditional_rebates_total" in quote_columns:
                batch_op.drop_column("conditional_rebates_total")
            if "clean_selling_price" in quote_columns:
                batch_op.drop_column("clean_selling_price")

    if "inventory_units" in existing_tables:
        inventory_columns = _existing_columns(inspector, "inventory_units")
        with op.batch_alter_table("inventory_units") as batch_op:
            for column_name in (
                "msrp_last_verified_at",
                "msrp_confidence",
                "msrp_vin_specific",
                "msrp_source_type",
                "msrp_source_rank",
                "displayed_dealer_msrp",
                "credit_program_msrp",
                "monroney_total_price",
                "destination_charge",
                "factory_options_total",
                "base_msrp",
            ):
                if column_name in inventory_columns:
                    batch_op.drop_column(column_name)

    if "vehicle_requests" in existing_tables:
        vehicle_request_columns = _existing_columns(inspector, "vehicle_requests")
        with op.batch_alter_table("vehicle_requests") as batch_op:
            for column_name in (
                "pricing_confidence",
                "target_mode",
                "pricing_mode",
                "walk_away_otd",
                "registration_state",
                "registration_county",
                "registration_zip",
            ):
                if column_name in vehicle_request_columns:
                    batch_op.drop_column(column_name)

    if "target_price_snapshots" in existing_tables:
        op.drop_table("target_price_snapshots")
    if "msrp_resolutions" in existing_tables:
        op.drop_table("msrp_resolutions")
    if "vehicle_identity_snapshots" in existing_tables:
        op.drop_index("ix_vehicle_identity_snapshots_vin", table_name="vehicle_identity_snapshots")
        op.drop_table("vehicle_identity_snapshots")
    if "incentive_rule_versions" in existing_tables:
        op.drop_table("incentive_rule_versions")
    if "state_rule_versions" in existing_tables:
        op.drop_table("state_rule_versions")
    if "official_source_refs" in existing_tables:
        op.drop_table("official_source_refs")

