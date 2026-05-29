"""Add autopilot activation requests

Revision ID: 5d8f2a1c9b44
Revises: c7a1d4e9f2b3
Create Date: 2026-05-28 23:55:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5d8f2a1c9b44"
down_revision: Union[str, Sequence[str], None] = "c7a1d4e9f2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(
    inspector,
    table_name: str,
    index_name: str,
    columns: list[str],
    *,
    unique: bool = False,
) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_activation_requests" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_activation_requests",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("readiness_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("requested_at", sa.DateTime(), nullable=True),
            sa.Column("requested_by_buyer_id", sa.Integer(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("reviewed_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("kickoff_plan_json", sa.JSON(), nullable=True),
            sa.Column("blocked_reason", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["requested_by_buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["reviewed_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "vehicle_request_id",
                name="uq_autopilot_activation_requests_vehicle_request_id",
            ),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in (
        ("ix_autopilot_activation_requests_id", ["id"]),
        ("ix_autopilot_activation_requests_buyer_id", ["buyer_id"]),
        ("ix_autopilot_activation_requests_vehicle_request_id", ["vehicle_request_id"]),
        ("ix_autopilot_activation_requests_status", ["status"]),
        ("ix_autopilot_activation_requests_requested_at", ["requested_at"]),
        ("ix_autopilot_activation_requests_requested_by_buyer_id", ["requested_by_buyer_id"]),
        ("ix_autopilot_activation_requests_reviewed_by_operator_id", ["reviewed_by_operator_id"]),
    ):
        _create_index_if_missing(inspector, "autopilot_activation_requests", index_name, columns)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_activation_requests" not in _existing_tables(inspector):
        return
    for index_name in (
        "ix_autopilot_activation_requests_reviewed_by_operator_id",
        "ix_autopilot_activation_requests_requested_by_buyer_id",
        "ix_autopilot_activation_requests_requested_at",
        "ix_autopilot_activation_requests_status",
        "ix_autopilot_activation_requests_vehicle_request_id",
        "ix_autopilot_activation_requests_buyer_id",
        "ix_autopilot_activation_requests_id",
    ):
        if index_name in _existing_indexes(inspector, "autopilot_activation_requests"):
            op.drop_index(index_name, table_name="autopilot_activation_requests")
            inspector = sa.inspect(bind)
    op.drop_table("autopilot_activation_requests")
