"""Add autopilot launch eligibility rules

Revision ID: 8a6d1e2f3c4b
Revises: 7f2b4c6d8e90
Create Date: 2026-05-29 04:45:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a6d1e2f3c4b"
down_revision: Union[str, Sequence[str], None] = "7f2b4c6d8e90"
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
    if "autopilot_launch_eligibility_rules" not in _existing_tables(inspector):
        op.create_table(
            "autopilot_launch_eligibility_rules",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("state_code", sa.String(), nullable=False),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("disclosure_version", sa.String(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("source", sa.String(), nullable=True),
            sa.Column("active", sa.Boolean(), nullable=True),
            sa.Column("effective_from", sa.DateTime(), nullable=True),
            sa.Column("effective_to", sa.DateTime(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_autopilot_launch_eligibility_rules_id", ["id"], False),
        ("ix_autopilot_launch_eligibility_rules_state_code", ["state_code"], False),
        ("ix_autopilot_launch_eligibility_rules_channel", ["channel"], False),
        ("ix_autopilot_launch_eligibility_rules_status", ["status"], False),
        ("ix_autopilot_launch_eligibility_rules_disclosure_version", ["disclosure_version"], False),
        ("ix_autopilot_launch_eligibility_rules_active", ["active"], False),
        ("ix_autopilot_launch_eligibility_rules_effective_from", ["effective_from"], False),
        ("ix_autopilot_launch_eligibility_rules_effective_to", ["effective_to"], False),
        (
            "ix_autopilot_launch_eligibility_rules_state_channel_disclosure",
            ["state_code", "channel", "disclosure_version"],
            False,
        ),
    ):
        _create_index_if_missing(inspector, "autopilot_launch_eligibility_rules", index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "autopilot_launch_eligibility_rules" not in _existing_tables(inspector):
        return
    for index_name in (
        "ix_autopilot_launch_eligibility_rules_state_channel_disclosure",
        "ix_autopilot_launch_eligibility_rules_effective_to",
        "ix_autopilot_launch_eligibility_rules_effective_from",
        "ix_autopilot_launch_eligibility_rules_active",
        "ix_autopilot_launch_eligibility_rules_disclosure_version",
        "ix_autopilot_launch_eligibility_rules_status",
        "ix_autopilot_launch_eligibility_rules_channel",
        "ix_autopilot_launch_eligibility_rules_state_code",
        "ix_autopilot_launch_eligibility_rules_id",
    ):
        if index_name in _existing_indexes(inspector, "autopilot_launch_eligibility_rules"):
            op.drop_index(index_name, table_name="autopilot_launch_eligibility_rules")
            inspector = sa.inspect(bind)
    op.drop_table("autopilot_launch_eligibility_rules")
