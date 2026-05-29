"""Add autopilot dealer target sets

Revision ID: 9f4e2a7c6d1b
Revises: 8a6d1e2f3c4b
Create Date: 2026-05-29 15:15:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9f4e2a7c6d1b"
down_revision: Union[str, Sequence[str], None] = "8a6d1e2f3c4b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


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
    if "autopilot_dealer_target_sets" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_dealer_target_sets",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("activation_request_id", sa.Integer(), nullable=False),
            sa.Column("outreach_run_id", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("idempotency_key", sa.String(), nullable=False),
            sa.Column("source", sa.String(), nullable=False),
            sa.Column("strategy_version", sa.String(), nullable=False),
            sa.Column("target_count", sa.Integer(), nullable=True),
            sa.Column("included_target_count", sa.Integer(), nullable=True),
            sa.Column("blocked_target_count", sa.Integer(), nullable=True),
            sa.Column("review_required_target_count", sa.Integer(), nullable=True),
            sa.Column("missing_context_target_count", sa.Integer(), nullable=True),
            sa.Column("side_effect_counts_json", sa.JSON(), nullable=True),
            sa.Column("forbidden_side_effects_confirmed", sa.Boolean(), nullable=True),
            sa.Column("created_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["activation_request_id"], ["autopilot_activation_requests.id"]),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["created_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["outreach_run_id"], ["autopilot_outreach_runs.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("idempotency_key", name="uq_autopilot_dealer_target_sets_idempotency_key"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_dealer_target_sets_id", ["id"], False),
        ("ix_autopilot_dealer_target_sets_buyer_id", ["buyer_id"], False),
        ("ix_autopilot_dealer_target_sets_vehicle_request_id", ["vehicle_request_id"], False),
        ("ix_autopilot_dealer_target_sets_activation_request_id", ["activation_request_id"], False),
        ("ix_autopilot_dealer_target_sets_outreach_run_id", ["outreach_run_id"], False),
        ("ix_autopilot_dealer_target_sets_status", ["status"], False),
        ("ix_autopilot_dealer_target_sets_idempotency_key", ["idempotency_key"], True),
        ("ix_autopilot_dealer_target_sets_created_by_operator_id", ["created_by_operator_id"], False),
        ("ix_autopilot_dealer_target_sets_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, "autopilot_dealer_target_sets", index_name, columns, unique=unique)
        inspector = sa.inspect(bind)

    if "autopilot_dealer_targets" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_dealer_targets",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("target_set_id", sa.Integer(), nullable=False),
            sa.Column("dealer_id", sa.Integer(), nullable=True),
            sa.Column("dealer_name", sa.String(), nullable=False),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("recommended_order", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("route_priority", sa.Integer(), nullable=True),
            sa.Column("trust_score", sa.Float(), nullable=True),
            sa.Column("launch_eligibility_status", sa.String(), nullable=True),
            sa.Column("contact_point_id", sa.Integer(), nullable=True),
            sa.Column("contact_evidence_summary_json", sa.JSON(), nullable=True),
            sa.Column("blocking_reasons_json", sa.JSON(), nullable=True),
            sa.Column("warnings_json", sa.JSON(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["contact_point_id"], ["dealer_contact_points.id"]),
            sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
            sa.ForeignKeyConstraint(["target_set_id"], ["autopilot_dealer_target_sets.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_dealer_targets_id", ["id"], False),
        ("ix_autopilot_dealer_targets_target_set_id", ["target_set_id"], False),
        ("ix_autopilot_dealer_targets_dealer_id", ["dealer_id"], False),
        ("ix_autopilot_dealer_targets_contact_point_id", ["contact_point_id"], False),
        ("ix_autopilot_dealer_targets_channel", ["channel"], False),
        ("ix_autopilot_dealer_targets_status", ["status"], False),
        ("ix_autopilot_dealer_targets_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, "autopilot_dealer_targets", index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_dealer_targets" in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_dealer_targets_created_at",
            "ix_autopilot_dealer_targets_status",
            "ix_autopilot_dealer_targets_channel",
            "ix_autopilot_dealer_targets_contact_point_id",
            "ix_autopilot_dealer_targets_dealer_id",
            "ix_autopilot_dealer_targets_target_set_id",
            "ix_autopilot_dealer_targets_id",
        ):
            if index_name in _existing_indexes(inspector, "autopilot_dealer_targets"):
                op.drop_index(index_name, table_name="autopilot_dealer_targets")
                inspector = sa.inspect(bind)
        op.drop_table("autopilot_dealer_targets")

    inspector = sa.inspect(bind)
    if "autopilot_dealer_target_sets" in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_dealer_target_sets_created_at",
            "ix_autopilot_dealer_target_sets_created_by_operator_id",
            "ix_autopilot_dealer_target_sets_idempotency_key",
            "ix_autopilot_dealer_target_sets_status",
            "ix_autopilot_dealer_target_sets_outreach_run_id",
            "ix_autopilot_dealer_target_sets_activation_request_id",
            "ix_autopilot_dealer_target_sets_vehicle_request_id",
            "ix_autopilot_dealer_target_sets_buyer_id",
            "ix_autopilot_dealer_target_sets_id",
        ):
            if index_name in _existing_indexes(inspector, "autopilot_dealer_target_sets"):
                op.drop_index(index_name, table_name="autopilot_dealer_target_sets")
                inspector = sa.inspect(bind)
        op.drop_table("autopilot_dealer_target_sets")
