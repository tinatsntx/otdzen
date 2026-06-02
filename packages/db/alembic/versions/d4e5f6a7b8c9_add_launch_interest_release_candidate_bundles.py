"""Add launch interest release candidate bundles

Revision ID: d4e5f6a7b8c9
Revises: c3f4a5b6d7e8
Create Date: 2026-06-02 14:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3f4a5b6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "launch_interest_release_candidate_bundles"


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector) -> set[str]:
    if TABLE_NAME not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(TABLE_NAME)}


def _create_index_if_missing(inspector, index_name: str, columns: list[str], *, unique: bool = False) -> None:
    if index_name in _existing_indexes(inspector):
        return
    op.create_index(index_name, TABLE_NAME, columns, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if TABLE_NAME not in _existing_tables(inspector):
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("launch_interest_id", sa.Integer(), nullable=False),
            sa.Column("bundle_key", sa.String(), nullable=False),
            sa.Column(
                "bundle_version",
                sa.String(),
                nullable=False,
                server_default="founding-access-release-candidate-bundle-v1",
            ),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("launch_ready", sa.Boolean(), nullable=True),
            sa.Column("readiness_score", sa.Integer(), nullable=True),
            sa.Column("approval_status", sa.String(), nullable=False, server_default="not_reviewed"),
            sa.Column("source_updated_at", sa.DateTime(), nullable=True),
            sa.Column("evidence_snapshot_ids", sa.JSON(), nullable=True),
            sa.Column("bundle_payload_json", sa.JSON(), nullable=True),
            sa.Column("readiness_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("prep_pack_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("invite_template_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("approval_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("evidence_snapshot_refs_json", sa.JSON(), nullable=True),
            sa.Column("release_gate_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("blockers_json", sa.JSON(), nullable=True),
            sa.Column("warnings_json", sa.JSON(), nullable=True),
            sa.Column("safety_boundaries_json", sa.JSON(), nullable=True),
            sa.Column("fingerprint", sa.String(), nullable=False),
            sa.Column("read_only", sa.Boolean(), nullable=True),
            sa.Column("immutable", sa.Boolean(), nullable=True),
            sa.Column("privacy_safe", sa.Boolean(), nullable=True),
            sa.Column("no_email_draft_created", sa.Boolean(), nullable=True),
            sa.Column("no_invite_sent", sa.Boolean(), nullable=True),
            sa.Column("no_email_provider_called", sa.Boolean(), nullable=True),
            sa.Column("no_notification_created", sa.Boolean(), nullable=True),
            sa.Column("no_queue_execution", sa.Boolean(), nullable=True),
            sa.Column("no_checkout_started", sa.Boolean(), nullable=True),
            sa.Column("no_payment_collected", sa.Boolean(), nullable=True),
            sa.Column("no_subscription_started", sa.Boolean(), nullable=True),
            sa.Column("no_dealer_outreach_started", sa.Boolean(), nullable=True),
            sa.Column("no_stripe_runtime_used", sa.Boolean(), nullable=True),
            sa.Column("created_by_operator_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["created_by_operator_id"], ["operator_users.id"]),
            sa.ForeignKeyConstraint(["launch_interest_id"], ["launch_interests.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("fingerprint", name="uq_launch_interest_release_bundle_fingerprint"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns, unique in (
        ("ix_launch_interest_release_bundles_id", ["id"], False),
        ("ix_launch_interest_release_bundles_launch_interest_id", ["launch_interest_id"], False),
        ("ix_launch_interest_release_bundles_bundle_key", ["bundle_key"], True),
        ("ix_launch_interest_release_bundles_status", ["status"], False),
        ("ix_launch_interest_release_bundles_launch_ready", ["launch_ready"], False),
        ("ix_launch_interest_release_bundles_approval_status", ["approval_status"], False),
        ("ix_launch_interest_release_bundles_source_updated", ["source_updated_at"], False),
        ("ix_launch_interest_release_bundles_operator", ["created_by_operator_id"], False),
        ("ix_launch_interest_release_bundles_created_at", ["created_at"], False),
    ):
        _create_index_if_missing(inspector, index_name, columns, unique=unique)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if TABLE_NAME in _existing_tables(inspector):
        for index_name in (
            "ix_launch_interest_release_bundles_created_at",
            "ix_launch_interest_release_bundles_operator",
            "ix_launch_interest_release_bundles_source_updated",
            "ix_launch_interest_release_bundles_approval_status",
            "ix_launch_interest_release_bundles_launch_ready",
            "ix_launch_interest_release_bundles_status",
            "ix_launch_interest_release_bundles_bundle_key",
            "ix_launch_interest_release_bundles_launch_interest_id",
            "ix_launch_interest_release_bundles_id",
        ):
            if index_name in _existing_indexes(inspector):
                op.drop_index(index_name, table_name=TABLE_NAME)
                inspector = sa.inspect(bind)
        op.drop_table(TABLE_NAME)
