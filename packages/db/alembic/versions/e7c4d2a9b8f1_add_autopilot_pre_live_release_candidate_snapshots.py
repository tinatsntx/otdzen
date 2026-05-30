"""Add autopilot pre-live release candidate snapshots

Revision ID: e7c4d2a9b8f1
Revises: d5a9c3e1f0b2
Create Date: 2026-05-30 16:25:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7c4d2a9b8f1"
down_revision: Union[str, Sequence[str], None] = "d5a9c3e1f0b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "autopilot_pre_live_release_candidate_snapshots"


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
            sa.Column("snapshot_key", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("ready_for_go_review", sa.Boolean(), nullable=True),
            sa.Column("activation_request_id", sa.Integer(), nullable=True),
            sa.Column("outreach_run_id", sa.Integer(), nullable=True),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("runbook_generated_at", sa.DateTime(), nullable=True),
            sa.Column("snapshot_payload_json", sa.JSON(), nullable=True),
            sa.Column("provider_registry_json", sa.JSON(), nullable=True),
            sa.Column("approval_evidence_summary_json", sa.JSON(), nullable=True),
            sa.Column("ci_eval_gate_summary_json", sa.JSON(), nullable=True),
            sa.Column("final_readiness_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("noop_rehearsal_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("no_outbound_proof_json", sa.JSON(), nullable=True),
            sa.Column("launch_eligibility_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("blockers_json", sa.JSON(), nullable=True),
            sa.Column("warnings_json", sa.JSON(), nullable=True),
            sa.Column("fingerprint", sa.String(), nullable=False),
            sa.Column("read_only", sa.Boolean(), nullable=True),
            sa.Column("immutable", sa.Boolean(), nullable=True),
            sa.Column("live_outbound_enabled", sa.Boolean(), nullable=True),
            sa.Column("external_provider_called", sa.Boolean(), nullable=True),
            sa.Column("outbound_record_created", sa.Boolean(), nullable=True),
            sa.Column("outreach_triggered", sa.Boolean(), nullable=True),
            sa.Column("forbidden_side_effects_confirmed", sa.Boolean(), nullable=True),
            sa.Column("created_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["activation_request_id"], ["autopilot_activation_requests.id"]),
            sa.ForeignKeyConstraint(["created_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["outreach_run_id"], ["autopilot_outreach_runs.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("fingerprint", name="uq_autopilot_pre_live_rc_snap_fingerprint"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_pre_live_rc_id", ["id"], False),
        ("ix_autopilot_pre_live_rc_snapshot_key", ["snapshot_key"], True),
        ("ix_autopilot_pre_live_rc_fingerprint", ["fingerprint"], True),
        ("ix_autopilot_pre_live_rc_status", ["status"], False),
        ("ix_autopilot_pre_live_rc_ready", ["ready_for_go_review"], False),
        ("ix_autopilot_pre_live_rc_activation", ["activation_request_id"], False),
        ("ix_autopilot_pre_live_rc_run", ["outreach_run_id"], False),
        ("ix_autopilot_pre_live_rc_vehicle", ["vehicle_request_id"], False),
        ("ix_autopilot_pre_live_rc_generated", ["runbook_generated_at"], False),
        ("ix_autopilot_pre_live_rc_operator", ["created_by_operator_id"], False),
        ("ix_autopilot_pre_live_rc_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if TABLE_NAME in _existing_tables(inspector):
        for index_name in (
            "ix_autopilot_pre_live_rc_created_at",
            "ix_autopilot_pre_live_rc_operator",
            "ix_autopilot_pre_live_rc_generated",
            "ix_autopilot_pre_live_rc_vehicle",
            "ix_autopilot_pre_live_rc_run",
            "ix_autopilot_pre_live_rc_activation",
            "ix_autopilot_pre_live_rc_ready",
            "ix_autopilot_pre_live_rc_status",
            "ix_autopilot_pre_live_rc_fingerprint",
            "ix_autopilot_pre_live_rc_snapshot_key",
            "ix_autopilot_pre_live_rc_id",
        ):
            if index_name in _existing_indexes(inspector, TABLE_NAME):
                op.drop_index(index_name, table_name=TABLE_NAME)
                inspector = sa.inspect(bind)
        op.drop_table(TABLE_NAME)
