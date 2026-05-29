"""Add autopilot preflight reports

Revision ID: 6e9a1c2b3d4f
Revises: 5d8f2a1c9b44
Create Date: 2026-05-29 02:58:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6e9a1c2b3d4f"
down_revision: Union[str, Sequence[str], None] = "5d8f2a1c9b44"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str]) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_preflight_reports" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_preflight_reports",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("activation_request_id", sa.Integer(), nullable=False),
            sa.Column("approval_gate_id", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("readiness_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("kickoff_draft_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("authorization_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("channel_health_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("policy_decision_json", sa.JSON(), nullable=True),
            sa.Column("recommended_first_channel", sa.String(), nullable=True),
            sa.Column("blocked_reasons_json", sa.JSON(), nullable=True),
            sa.Column("warnings_json", sa.JSON(), nullable=True),
            sa.Column("forbidden_side_effects_confirmed", sa.Boolean(), nullable=True),
            sa.Column("side_effect_counts_json", sa.JSON(), nullable=True),
            sa.Column("created_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["activation_request_id"], ["autopilot_activation_requests.id"]),
            sa.ForeignKeyConstraint(["approval_gate_id"], ["approval_gates.id"]),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["created_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in (
        ("ix_autopilot_preflight_reports_id", ["id"]),
        ("ix_autopilot_preflight_reports_buyer_id", ["buyer_id"]),
        ("ix_autopilot_preflight_reports_vehicle_request_id", ["vehicle_request_id"]),
        ("ix_autopilot_preflight_reports_activation_request_id", ["activation_request_id"]),
        ("ix_autopilot_preflight_reports_approval_gate_id", ["approval_gate_id"]),
        ("ix_autopilot_preflight_reports_status", ["status"]),
        ("ix_autopilot_preflight_reports_created_by_operator_id", ["created_by_operator_id"]),
        ("ix_autopilot_preflight_reports_created_at", ["created_at"]),
    ):
        _create_index_if_missing(inspector, "autopilot_preflight_reports", index_name, columns)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_preflight_reports" not in _existing_tables(inspector):
        return
    for index_name in (
        "ix_autopilot_preflight_reports_created_at",
        "ix_autopilot_preflight_reports_created_by_operator_id",
        "ix_autopilot_preflight_reports_status",
        "ix_autopilot_preflight_reports_approval_gate_id",
        "ix_autopilot_preflight_reports_activation_request_id",
        "ix_autopilot_preflight_reports_vehicle_request_id",
        "ix_autopilot_preflight_reports_buyer_id",
        "ix_autopilot_preflight_reports_id",
    ):
        if index_name in _existing_indexes(inspector, "autopilot_preflight_reports"):
            op.drop_index(index_name, table_name="autopilot_preflight_reports")
            inspector = sa.inspect(bind)
    op.drop_table("autopilot_preflight_reports")
