"""Add autopilot outreach runs

Revision ID: 7f2b4c6d8e90
Revises: 6e9a1c2b3d4f
Create Date: 2026-05-29 03:35:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7f2b4c6d8e90"
down_revision: Union[str, Sequence[str], None] = "6e9a1c2b3d4f"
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
    if "autopilot_outreach_runs" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_outreach_runs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("activation_request_id", sa.Integer(), nullable=False),
            sa.Column("preflight_report_id", sa.Integer(), nullable=False),
            sa.Column("approval_gate_id", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("idempotency_key", sa.String(), nullable=False),
            sa.Column("recommended_first_channel", sa.String(), nullable=True),
            sa.Column("kickoff_draft_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("preflight_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("authorization_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("dealer_channel_plan_json", sa.JSON(), nullable=True),
            sa.Column("policy_decision_json", sa.JSON(), nullable=True),
            sa.Column("forbidden_side_effects_confirmed", sa.Boolean(), nullable=True),
            sa.Column("side_effect_counts_json", sa.JSON(), nullable=True),
            sa.Column("staged_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("staged_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("cancelled_at", sa.DateTime(), nullable=True),
            sa.Column("cancel_reason", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["activation_request_id"], ["autopilot_activation_requests.id"]),
            sa.ForeignKeyConstraint(["approval_gate_id"], ["approval_gates.id"]),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["preflight_report_id"], ["autopilot_preflight_reports.id"]),
            sa.ForeignKeyConstraint(["staged_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_outreach_runs_id", ["id"], False),
        ("ix_autopilot_outreach_runs_buyer_id", ["buyer_id"], False),
        ("ix_autopilot_outreach_runs_vehicle_request_id", ["vehicle_request_id"], False),
        ("ix_autopilot_outreach_runs_activation_request_id", ["activation_request_id"], False),
        ("ix_autopilot_outreach_runs_preflight_report_id", ["preflight_report_id"], False),
        ("ix_autopilot_outreach_runs_approval_gate_id", ["approval_gate_id"], False),
        ("ix_autopilot_outreach_runs_status", ["status"], False),
        ("ix_autopilot_outreach_runs_idempotency_key", ["idempotency_key"], True),
        ("ix_autopilot_outreach_runs_staged_by_operator_id", ["staged_by_operator_id"], False),
        ("ix_autopilot_outreach_runs_staged_at", ["staged_at"], False),
        ("ix_autopilot_outreach_runs_expires_at", ["expires_at"], False),
        ("ix_autopilot_outreach_runs_cancelled_at", ["cancelled_at"], False),
        ("ix_autopilot_outreach_runs_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, "autopilot_outreach_runs", index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_outreach_runs" not in _existing_tables(inspector):
        return
    for index_name in (
        "ix_autopilot_outreach_runs_created_at",
        "ix_autopilot_outreach_runs_cancelled_at",
        "ix_autopilot_outreach_runs_expires_at",
        "ix_autopilot_outreach_runs_staged_at",
        "ix_autopilot_outreach_runs_staged_by_operator_id",
        "ix_autopilot_outreach_runs_idempotency_key",
        "ix_autopilot_outreach_runs_status",
        "ix_autopilot_outreach_runs_approval_gate_id",
        "ix_autopilot_outreach_runs_preflight_report_id",
        "ix_autopilot_outreach_runs_activation_request_id",
        "ix_autopilot_outreach_runs_vehicle_request_id",
        "ix_autopilot_outreach_runs_buyer_id",
        "ix_autopilot_outreach_runs_id",
    ):
        if index_name in _existing_indexes(inspector, "autopilot_outreach_runs"):
            op.drop_index(index_name, table_name="autopilot_outreach_runs")
            inspector = sa.inspect(bind)
    op.drop_table("autopilot_outreach_runs")
