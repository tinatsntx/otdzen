"""Add product analytics events

Revision ID: c7a1d4e9f2b3
Revises: ab2d4e5f6a70
Create Date: 2026-05-28 23:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7a1d4e9f2b3"
down_revision: Union[str, Sequence[str], None] = "ab2d4e5f6a70"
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
    if "product_events" not in _existing_tables(inspector):
        op.create_table(
            "product_events",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("event_name", sa.String(), nullable=False),
            sa.Column("actor_type", sa.String(), nullable=True),
            sa.Column("buyer_id", sa.Integer(), nullable=True),
            sa.Column("anonymous_id", sa.String(), nullable=True),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=True),
            sa.Column("entity_type", sa.String(), nullable=True),
            sa.Column("entity_id", sa.String(), nullable=True),
            sa.Column("source", sa.String(), nullable=True),
            sa.Column("route", sa.String(), nullable=True),
            sa.Column("properties_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for index_name, columns in (
        ("ix_product_events_id", ["id"]),
        ("ix_product_events_event_name", ["event_name"]),
        ("ix_product_events_buyer_id", ["buyer_id"]),
        ("ix_product_events_anonymous_id", ["anonymous_id"]),
        ("ix_product_events_vehicle_request_id", ["vehicle_request_id"]),
        ("ix_product_events_created_at", ["created_at"]),
        ("ix_product_events_entity_lookup", ["entity_type", "entity_id"]),
        ("ix_product_events_entity_type", ["entity_type"]),
        ("ix_product_events_entity_id", ["entity_id"]),
    ):
        _create_index_if_missing(inspector, "product_events", index_name, columns)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "product_events" not in _existing_tables(inspector):
        return
    for index_name in (
        "ix_product_events_entity_id",
        "ix_product_events_entity_type",
        "ix_product_events_entity_lookup",
        "ix_product_events_created_at",
        "ix_product_events_vehicle_request_id",
        "ix_product_events_anonymous_id",
        "ix_product_events_buyer_id",
        "ix_product_events_event_name",
        "ix_product_events_id",
    ):
        if index_name in _existing_indexes(inspector, "product_events"):
            op.drop_index(index_name, table_name="product_events")
            inspector = sa.inspect(bind)
    op.drop_table("product_events")
