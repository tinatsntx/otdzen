"""Add autopilot no-op execution reports

Revision ID: c9f1a2b3d4e5
Revises: b8d7e6f5a4c3
Create Date: 2026-05-29 18:45:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c9f1a2b3d4e5"
down_revision: Union[str, Sequence[str], None] = "b8d7e6f5a4c3"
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

    if "autopilot_noop_execution_reports" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_noop_execution_reports",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("activation_request_id", sa.Integer(), nullable=False),
            sa.Column("outreach_run_id", sa.Integer(), nullable=False),
            sa.Column("envelope_set_id", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("idempotency_key", sa.String(), nullable=False),
            sa.Column("adapter_name", sa.String(), nullable=False),
            sa.Column("final_readiness_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("target_count", sa.Integer(), nullable=True),
            sa.Column("simulated_success_count", sa.Integer(), nullable=True),
            sa.Column("simulated_blocked_count", sa.Integer(), nullable=True),
            sa.Column("simulated_missing_context_count", sa.Integer(), nullable=True),
            sa.Column("side_effect_counts_json", sa.JSON(), nullable=True),
            sa.Column("forbidden_side_effects_confirmed", sa.Boolean(), nullable=True),
            sa.Column("created_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["activation_request_id"], ["autopilot_activation_requests.id"]),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["created_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["envelope_set_id"], ["autopilot_target_envelope_sets.id"]),
            sa.ForeignKeyConstraint(["outreach_run_id"], ["autopilot_outreach_runs.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("idempotency_key", name="uq_autopilot_noop_execution_reports_idempotency_key"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_noop_execution_reports_id", ["id"], False),
        ("ix_autopilot_noop_execution_reports_buyer_id", ["buyer_id"], False),
        ("ix_autopilot_noop_execution_reports_vehicle_request_id", ["vehicle_request_id"], False),
        ("ix_autopilot_noop_execution_reports_activation_request_id", ["activation_request_id"], False),
        ("ix_autopilot_noop_execution_reports_outreach_run_id", ["outreach_run_id"], False),
        ("ix_autopilot_noop_execution_reports_envelope_set_id", ["envelope_set_id"], False),
        ("ix_autopilot_noop_execution_reports_status", ["status"], False),
        ("ix_autopilot_noop_execution_reports_idempotency_key", ["idempotency_key"], True),
        ("ix_autopilot_noop_execution_reports_adapter_name", ["adapter_name"], False),
        ("ix_autopilot_noop_execution_reports_created_by_operator_id", ["created_by_operator_id"], False),
        ("ix_autopilot_noop_execution_reports_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, "autopilot_noop_execution_reports", index_name, columns, unique=unique)
        inspector = sa.inspect(bind)

    if "autopilot_noop_execution_items" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_noop_execution_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("report_id", sa.Integer(), nullable=False),
            sa.Column("target_envelope_id", sa.Integer(), nullable=False),
            sa.Column("dealer_id", sa.Integer(), nullable=True),
            sa.Column("dealer_name", sa.String(), nullable=False),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("policy_decision_json", sa.JSON(), nullable=True),
            sa.Column("launch_eligibility_status", sa.String(), nullable=True),
            sa.Column("template_id", sa.String(), nullable=True),
            sa.Column("template_version", sa.String(), nullable=True),
            sa.Column("draft_fingerprint", sa.String(), nullable=True),
            sa.Column("simulated_provider_result_json", sa.JSON(), nullable=True),
            sa.Column("blocking_reasons_json", sa.JSON(), nullable=True),
            sa.Column("warnings_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["dealer_id"], ["dealers.id"]),
            sa.ForeignKeyConstraint(["report_id"], ["autopilot_noop_execution_reports.id"]),
            sa.ForeignKeyConstraint(["target_envelope_id"], ["autopilot_target_envelopes.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_noop_execution_items_id", ["id"], False),
        ("ix_autopilot_noop_execution_items_report_id", ["report_id"], False),
        ("ix_autopilot_noop_execution_items_target_envelope_id", ["target_envelope_id"], False),
        ("ix_autopilot_noop_execution_items_dealer_id", ["dealer_id"], False),
        ("ix_autopilot_noop_execution_items_channel", ["channel"], False),
        ("ix_autopilot_noop_execution_items_status", ["status"], False),
        ("ix_autopilot_noop_execution_items_launch_eligibility_status", ["launch_eligibility_status"], False),
        ("ix_autopilot_noop_execution_items_template_id", ["template_id"], False),
        ("ix_autopilot_noop_execution_items_template_version", ["template_version"], False),
        ("ix_autopilot_noop_execution_items_draft_fingerprint", ["draft_fingerprint"], False),
        ("ix_autopilot_noop_execution_items_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, "autopilot_noop_execution_items", index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "autopilot_noop_execution_items" in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_noop_execution_items_created_at",
            "ix_autopilot_noop_execution_items_draft_fingerprint",
            "ix_autopilot_noop_execution_items_template_version",
            "ix_autopilot_noop_execution_items_template_id",
            "ix_autopilot_noop_execution_items_launch_eligibility_status",
            "ix_autopilot_noop_execution_items_status",
            "ix_autopilot_noop_execution_items_channel",
            "ix_autopilot_noop_execution_items_dealer_id",
            "ix_autopilot_noop_execution_items_target_envelope_id",
            "ix_autopilot_noop_execution_items_report_id",
            "ix_autopilot_noop_execution_items_id",
        ):
            if index_name in _existing_indexes(inspector, "autopilot_noop_execution_items"):
                op.drop_index(index_name, table_name="autopilot_noop_execution_items")
                inspector = sa.inspect(bind)
        op.drop_table("autopilot_noop_execution_items")

    inspector = sa.inspect(bind)
    if "autopilot_noop_execution_reports" in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_noop_execution_reports_created_at",
            "ix_autopilot_noop_execution_reports_created_by_operator_id",
            "ix_autopilot_noop_execution_reports_adapter_name",
            "ix_autopilot_noop_execution_reports_idempotency_key",
            "ix_autopilot_noop_execution_reports_status",
            "ix_autopilot_noop_execution_reports_envelope_set_id",
            "ix_autopilot_noop_execution_reports_outreach_run_id",
            "ix_autopilot_noop_execution_reports_activation_request_id",
            "ix_autopilot_noop_execution_reports_vehicle_request_id",
            "ix_autopilot_noop_execution_reports_buyer_id",
            "ix_autopilot_noop_execution_reports_id",
        ):
            if index_name in _existing_indexes(inspector, "autopilot_noop_execution_reports"):
                op.drop_index(index_name, table_name="autopilot_noop_execution_reports")
                inspector = sa.inspect(bind)
        op.drop_table("autopilot_noop_execution_reports")
