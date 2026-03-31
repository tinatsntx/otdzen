"""Add webform routing and masked SMS bridge stack

Revision ID: 8b1d4e6c9a2f
Revises: 7e9d0c2a1f4b
Create Date: 2026-03-31 19:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "8b1d4e6c9a2f"
down_revision: Union[str, Sequence[str], None] = "7e9d0c2a1f4b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(inspector, table_name: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "dealer_contact_points" not in existing_tables:
        op.create_table(
            "dealer_contact_points",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("dealer_id", sa.Integer(), sa.ForeignKey("dealers.id"), nullable=False),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("label", sa.String(), nullable=True),
            sa.Column("contact_value", sa.String(), nullable=True),
            sa.Column("endpoint_url", sa.String(), nullable=True),
            sa.Column("contact_role", sa.String(), nullable=True),
            sa.Column("route_priority", sa.Integer(), nullable=True),
            sa.Column("score", sa.Float(), nullable=True),
            sa.Column("discovery_source", sa.String(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=True, server_default=sa.true()),
            sa.Column("last_verified_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_dealer_contact_points_dealer_id", "dealer_contact_points", ["dealer_id"], unique=False)

    if "route_strategies" not in existing_tables:
        op.create_table(
            "route_strategies",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id"), nullable=True),
            sa.Column("dealer_id", sa.Integer(), sa.ForeignKey("dealers.id"), nullable=True),
            sa.Column("selected_contact_point_id", sa.Integer(), sa.ForeignKey("dealer_contact_points.id"), nullable=True),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("strategy_type", sa.String(), nullable=False, server_default="best_available"),
            sa.Column("score", sa.Float(), nullable=True),
            sa.Column("rationale_json", sa.JSON(), nullable=True),
            sa.Column("policy_status", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_route_strategies_conversation_id", "route_strategies", ["conversation_id"], unique=False)
        op.create_index("ix_route_strategies_dealer_id", "route_strategies", ["dealer_id"], unique=False)

    if "webform_recipes" not in existing_tables:
        op.create_table(
            "webform_recipes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("dealer_id", sa.Integer(), sa.ForeignKey("dealers.id"), nullable=True),
            sa.Column("dealer_domain", sa.String(), nullable=True),
            sa.Column("form_url", sa.String(), nullable=False),
            sa.Column("version_label", sa.String(), nullable=False),
            sa.Column("recipe_json", sa.JSON(), nullable=True),
            sa.Column("active", sa.Boolean(), nullable=True, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_webform_recipes_dealer_id", "webform_recipes", ["dealer_id"], unique=False)
        op.create_index("ix_webform_recipes_dealer_domain", "webform_recipes", ["dealer_domain"], unique=False)

    if "webform_attempts" not in existing_tables:
        op.create_table(
            "webform_attempts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id"), nullable=False),
            sa.Column("dealer_id", sa.Integer(), sa.ForeignKey("dealers.id"), nullable=False),
            sa.Column("dealer_contact_point_id", sa.Integer(), sa.ForeignKey("dealer_contact_points.id"), nullable=True),
            sa.Column("webform_recipe_id", sa.Integer(), sa.ForeignKey("webform_recipes.id"), nullable=True),
            sa.Column("provider", sa.String(), nullable=False, server_default="playwright"),
            sa.Column("status", sa.String(), nullable=False, server_default="prepared"),
            sa.Column("request_payload_json", sa.JSON(), nullable=True),
            sa.Column("result_json", sa.JSON(), nullable=True),
            sa.Column("screenshot_artifact_id", sa.String(), sa.ForeignKey("artifacts.id"), nullable=True),
            sa.Column("dom_artifact_id", sa.String(), sa.ForeignKey("artifacts.id"), nullable=True),
            sa.Column("submitted_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_webform_attempts_conversation_id", "webform_attempts", ["conversation_id"], unique=False)
        op.create_index("ix_webform_attempts_dealer_id", "webform_attempts", ["dealer_id"], unique=False)

    if "masked_number_bindings" not in existing_tables:
        op.create_table(
            "masked_number_bindings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id"), nullable=False),
            sa.Column("dealer_id", sa.Integer(), sa.ForeignKey("dealers.id"), nullable=True),
            sa.Column("buyer_id", sa.Integer(), sa.ForeignKey("buyers.id"), nullable=True),
            sa.Column("provider", sa.String(), nullable=False, server_default="self_managed_twilio"),
            sa.Column("phone_number", sa.String(), nullable=False),
            sa.Column("external_number", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="active"),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("allocated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("released_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_masked_number_bindings_conversation_id", "masked_number_bindings", ["conversation_id"], unique=False)
        op.create_index("ix_masked_number_bindings_phone_number", "masked_number_bindings", ["phone_number"], unique=False)

    if "sms_bridge_states" not in existing_tables:
        op.create_table(
            "sms_bridge_states",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id"), nullable=False),
            sa.Column("masked_number_binding_id", sa.Integer(), sa.ForeignKey("masked_number_bindings.id"), nullable=True),
            sa.Column("state", sa.String(), nullable=False, server_default="awaiting_dealer_sms"),
            sa.Column("dealer_phone", sa.String(), nullable=True),
            sa.Column("salesperson_email", sa.String(), nullable=True),
            sa.Column("captured_vin", sa.String(), nullable=True),
            sa.Column("captured_stock_number", sa.String(), nullable=True),
            sa.Column("opt_out_at", sa.DateTime(), nullable=True),
            sa.Column("handoff_completed_at", sa.DateTime(), nullable=True),
            sa.Column("last_inbound_at", sa.DateTime(), nullable=True),
            sa.Column("last_outbound_at", sa.DateTime(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_sms_bridge_states_conversation_id", "sms_bridge_states", ["conversation_id"], unique=False)

    if "contact_evidence" not in existing_tables:
        op.create_table(
            "contact_evidence",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id"), nullable=True),
            sa.Column("dealer_contact_point_id", sa.Integer(), sa.ForeignKey("dealer_contact_points.id"), nullable=True),
            sa.Column("webform_attempt_id", sa.Integer(), sa.ForeignKey("webform_attempts.id"), nullable=True),
            sa.Column("artifact_id", sa.String(), sa.ForeignKey("artifacts.id"), nullable=True),
            sa.Column("evidence_type", sa.String(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_contact_evidence_conversation_id", "contact_evidence", ["conversation_id"], unique=False)

    conversation_columns = _existing_columns(inspector, "conversations")
    with op.batch_alter_table("conversations") as batch_op:
        if "channel_strategy" not in conversation_columns:
            batch_op.add_column(sa.Column("channel_strategy", sa.String(), nullable=True))
        if "preferred_record_channel" not in conversation_columns:
            batch_op.add_column(sa.Column("preferred_record_channel", sa.String(), nullable=True))
        if "masked_number_binding_id" not in conversation_columns:
            batch_op.add_column(sa.Column("masked_number_binding_id", sa.Integer(), nullable=True))
        if "route_strategy_id" not in conversation_columns:
            batch_op.add_column(sa.Column("route_strategy_id", sa.Integer(), nullable=True))

    message_columns = _existing_columns(inspector, "messages")
    with op.batch_alter_table("messages") as batch_op:
        if "external_from" not in message_columns:
            batch_op.add_column(sa.Column("external_from", sa.String(), nullable=True))
        if "external_to" not in message_columns:
            batch_op.add_column(sa.Column("external_to", sa.String(), nullable=True))
        if "intent" not in message_columns:
            batch_op.add_column(sa.Column("intent", sa.String(), nullable=True))
        if "parsed_entities_json" not in message_columns:
            batch_op.add_column(sa.Column("parsed_entities_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "messages" in existing_tables:
        message_columns = _existing_columns(inspector, "messages")
        with op.batch_alter_table("messages") as batch_op:
            if "parsed_entities_json" in message_columns:
                batch_op.drop_column("parsed_entities_json")
            if "intent" in message_columns:
                batch_op.drop_column("intent")
            if "external_to" in message_columns:
                batch_op.drop_column("external_to")
            if "external_from" in message_columns:
                batch_op.drop_column("external_from")

    if "conversations" in existing_tables:
        conversation_columns = _existing_columns(inspector, "conversations")
        with op.batch_alter_table("conversations") as batch_op:
            if "route_strategy_id" in conversation_columns:
                batch_op.drop_column("route_strategy_id")
            if "masked_number_binding_id" in conversation_columns:
                batch_op.drop_column("masked_number_binding_id")
            if "preferred_record_channel" in conversation_columns:
                batch_op.drop_column("preferred_record_channel")
            if "channel_strategy" in conversation_columns:
                batch_op.drop_column("channel_strategy")

    if "contact_evidence" in existing_tables:
        op.drop_index("ix_contact_evidence_conversation_id", table_name="contact_evidence")
        op.drop_table("contact_evidence")
    if "sms_bridge_states" in existing_tables:
        op.drop_index("ix_sms_bridge_states_conversation_id", table_name="sms_bridge_states")
        op.drop_table("sms_bridge_states")
    if "masked_number_bindings" in existing_tables:
        op.drop_index("ix_masked_number_bindings_phone_number", table_name="masked_number_bindings")
        op.drop_index("ix_masked_number_bindings_conversation_id", table_name="masked_number_bindings")
        op.drop_table("masked_number_bindings")
    if "webform_attempts" in existing_tables:
        op.drop_index("ix_webform_attempts_dealer_id", table_name="webform_attempts")
        op.drop_index("ix_webform_attempts_conversation_id", table_name="webform_attempts")
        op.drop_table("webform_attempts")
    if "webform_recipes" in existing_tables:
        op.drop_index("ix_webform_recipes_dealer_domain", table_name="webform_recipes")
        op.drop_index("ix_webform_recipes_dealer_id", table_name="webform_recipes")
        op.drop_table("webform_recipes")
    if "route_strategies" in existing_tables:
        op.drop_index("ix_route_strategies_dealer_id", table_name="route_strategies")
        op.drop_index("ix_route_strategies_conversation_id", table_name="route_strategies")
        op.drop_table("route_strategies")
    if "dealer_contact_points" in existing_tables:
        op.drop_index("ix_dealer_contact_points_dealer_id", table_name="dealer_contact_points")
        op.drop_table("dealer_contact_points")
