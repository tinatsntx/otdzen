"""Add autopilot outcome instrumentation

Revision ID: a8b7c6d5e4f3
Revises: f7a6b5c4d3e2
Create Date: 2026-06-07 13:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8b7c6d5e4f3"
down_revision: Union[str, Sequence[str], None] = "f7a6b5c4d3e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    try:
        return {column["name"] for column in inspector.get_columns(table_name)}
    except sa.exc.NoSuchTableError:
        return set()


def _existing_indexes(inspector, table_name: str) -> set[str]:
    try:
        return {index["name"] for index in inspector.get_indexes(table_name)}
    except sa.exc.NoSuchTableError:
        return set()


def _add_columns_if_missing(inspector, table_name: str, columns: list[sa.Column]) -> None:
    existing = _existing_columns(inspector, table_name)
    with op.batch_alter_table(table_name) as batch_op:
        for column in columns:
            if column.name not in existing:
                batch_op.add_column(column)


def _drop_columns_if_present(inspector, table_name: str, column_names: tuple[str, ...]) -> None:
    existing = _existing_columns(inspector, table_name)
    with op.batch_alter_table(table_name) as batch_op:
        for column_name in column_names:
            if column_name in existing:
                batch_op.drop_column(column_name)


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str]) -> None:
    if index_name not in _existing_indexes(inspector, table_name):
        op.create_index(index_name, table_name, columns)


def _drop_index_if_present(inspector, table_name: str, index_name: str) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        op.drop_index(index_name, table_name=table_name)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    _add_columns_if_missing(
        inspector,
        "autopilot_activation_payments",
        [
            sa.Column("refund_or_credit_window_ends_at", sa.DateTime(), nullable=True),
            sa.Column("refund_credit_eligibility_status", sa.String(), nullable=True),
            sa.Column("refund_credit_basis_json", sa.JSON(), nullable=True),
            sa.Column("eligibility_checked_at", sa.DateTime(), nullable=True),
        ],
    )
    _add_columns_if_missing(
        inspector,
        "autopilot_dealer_targets",
        [
            sa.Column("outbound_message_id", sa.Integer(), nullable=True),
            sa.Column("outreach_sent_at", sa.DateTime(), nullable=True),
            sa.Column("first_response_message_id", sa.Integer(), nullable=True),
            sa.Column("first_response_at", sa.DateTime(), nullable=True),
            sa.Column("first_quote_id", sa.Integer(), nullable=True),
            sa.Column("first_quote_at", sa.DateTime(), nullable=True),
            sa.Column("outcome_status", sa.String(), nullable=True),
            sa.Column("request_state_snapshot", sa.String(), nullable=True),
            sa.Column("dealer_state_snapshot", sa.String(), nullable=True),
            sa.Column("make_snapshot", sa.String(), nullable=True),
            sa.Column("dealer_group_snapshot", sa.String(), nullable=True),
            sa.Column("route_strategy_type_snapshot", sa.String(), nullable=True),
            sa.Column("route_channel_snapshot", sa.String(), nullable=True),
        ],
    )
    _add_columns_if_missing(
        inspector,
        "messages",
        [
            sa.Column("autopilot_outreach_run_id", sa.Integer(), nullable=True),
            sa.Column("autopilot_dealer_target_id", sa.Integer(), nullable=True),
        ],
    )
    _add_columns_if_missing(
        inspector,
        "quotes",
        [
            sa.Column("autopilot_outreach_run_id", sa.Integer(), nullable=True),
            sa.Column("autopilot_dealer_target_id", sa.Integer(), nullable=True),
        ],
    )

    inspector = sa.inspect(bind)
    for table_name, indexes in {
        "autopilot_activation_payments": (
            ("ix_autopilot_activation_payments_refund_credit_eligibility_status", ["refund_credit_eligibility_status"]),
        ),
        "autopilot_dealer_targets": (
            ("ix_autopilot_dealer_targets_outbound_message_id", ["outbound_message_id"]),
            ("ix_autopilot_dealer_targets_first_response_message_id", ["first_response_message_id"]),
            ("ix_autopilot_dealer_targets_first_quote_id", ["first_quote_id"]),
            ("ix_autopilot_dealer_targets_outcome_status", ["outcome_status"]),
            ("ix_autopilot_dealer_targets_request_state_snapshot", ["request_state_snapshot"]),
            ("ix_autopilot_dealer_targets_dealer_state_snapshot", ["dealer_state_snapshot"]),
            ("ix_autopilot_dealer_targets_make_snapshot", ["make_snapshot"]),
            ("ix_autopilot_dealer_targets_dealer_group_snapshot", ["dealer_group_snapshot"]),
            ("ix_autopilot_dealer_targets_route_strategy_type_snapshot", ["route_strategy_type_snapshot"]),
            ("ix_autopilot_dealer_targets_route_channel_snapshot", ["route_channel_snapshot"]),
        ),
        "messages": (
            ("ix_messages_autopilot_outreach_run_id", ["autopilot_outreach_run_id"]),
            ("ix_messages_autopilot_dealer_target_id", ["autopilot_dealer_target_id"]),
        ),
        "quotes": (
            ("ix_quotes_autopilot_outreach_run_id", ["autopilot_outreach_run_id"]),
            ("ix_quotes_autopilot_dealer_target_id", ["autopilot_dealer_target_id"]),
        ),
    }.items():
        for index_name, columns in indexes:
            _create_index_if_missing(inspector, table_name, index_name, columns)
            inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table_name, index_names in {
        "quotes": (
            "ix_quotes_autopilot_dealer_target_id",
            "ix_quotes_autopilot_outreach_run_id",
        ),
        "messages": (
            "ix_messages_autopilot_dealer_target_id",
            "ix_messages_autopilot_outreach_run_id",
        ),
        "autopilot_dealer_targets": (
            "ix_autopilot_dealer_targets_route_channel_snapshot",
            "ix_autopilot_dealer_targets_route_strategy_type_snapshot",
            "ix_autopilot_dealer_targets_dealer_group_snapshot",
            "ix_autopilot_dealer_targets_make_snapshot",
            "ix_autopilot_dealer_targets_dealer_state_snapshot",
            "ix_autopilot_dealer_targets_request_state_snapshot",
            "ix_autopilot_dealer_targets_outcome_status",
            "ix_autopilot_dealer_targets_first_quote_id",
            "ix_autopilot_dealer_targets_first_response_message_id",
            "ix_autopilot_dealer_targets_outbound_message_id",
        ),
        "autopilot_activation_payments": (
            "ix_autopilot_activation_payments_refund_credit_eligibility_status",
        ),
    }.items():
        for index_name in index_names:
            _drop_index_if_present(inspector, table_name, index_name)
            inspector = sa.inspect(bind)

    _drop_columns_if_present(
        inspector,
        "quotes",
        ("autopilot_dealer_target_id", "autopilot_outreach_run_id"),
    )
    inspector = sa.inspect(bind)
    _drop_columns_if_present(
        inspector,
        "messages",
        ("autopilot_dealer_target_id", "autopilot_outreach_run_id"),
    )
    inspector = sa.inspect(bind)
    _drop_columns_if_present(
        inspector,
        "autopilot_dealer_targets",
        (
            "route_channel_snapshot",
            "route_strategy_type_snapshot",
            "dealer_group_snapshot",
            "make_snapshot",
            "dealer_state_snapshot",
            "request_state_snapshot",
            "outcome_status",
            "first_quote_at",
            "first_quote_id",
            "first_response_at",
            "first_response_message_id",
            "outreach_sent_at",
            "outbound_message_id",
        ),
    )
    inspector = sa.inspect(bind)
    _drop_columns_if_present(
        inspector,
        "autopilot_activation_payments",
        (
            "eligibility_checked_at",
            "refund_credit_basis_json",
            "refund_credit_eligibility_status",
            "refund_or_credit_window_ends_at",
        ),
    )
