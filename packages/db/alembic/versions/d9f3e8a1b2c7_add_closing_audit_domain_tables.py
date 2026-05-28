"""Add closing audit domain tables

Revision ID: d9f3e8a1b2c7
Revises: 7b3a9d1c4e8f
Create Date: 2026-05-28 19:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d9f3e8a1b2c7"
down_revision: Union[str, Sequence[str], None] = "7b3a9d1c4e8f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CLOSING_DOCUMENT_TYPE = sa.Enum(
    "BUYERS_ORDER",
    "PURCHASE_WORKSHEET",
    "RETAIL_INSTALLMENT_CONTRACT",
    "LEASE_WORKSHEET",
    "DEALER_ADDENDUM",
    "CASH_DUE_SUMMARY",
    "FINAL_FEE_SHEET",
    "TRADE_PAYOFF_SUMMARY",
    "OTHER",
    name="closingdocumenttype",
)
CLOSING_AUDIT_STATUS = sa.Enum(
    "UPLOADED",
    "PARSED",
    "NEEDS_CLARIFICATION",
    "DRIFT_DETECTED",
    "CLEAR",
    "FAILED",
    name="closingauditstatus",
)
CLOSING_DRIFT_TYPE = sa.Enum(
    "TOTAL_DUE_CHANGED",
    "CASH_DUE_CHANGED",
    "MONTHLY_PAYMENT_CHANGED",
    "APR_CHANGED",
    "TERM_CHANGED",
    "DOWN_PAYMENT_CHANGED",
    "DOC_FEE_CHANGED",
    "TAX_TITLE_REGISTRATION_CHANGED",
    "ADD_ON_REINSERTED",
    "NEW_FEE_ADDED",
    "REBATE_REMOVED",
    "FINANCE_TERMS_ON_CASH_DEAL",
    "TRADE_VALUE_CHANGED",
    "TRADE_PAYOFF_CHANGED",
    "WARRANTY_OR_PRODUCT_INSERTED",
    "CONTRACT_OR_SIGNATURE_REQUIRED",
    "DEPOSIT_OR_PAYMENT_REQUESTED",
    "TITLE_REGISTRATION_COMMITMENT",
    "IDENTITY_OR_CREDIT_SENSITIVE",
    "AMBIGUOUS_TERM",
    "OTHER",
    name="closingdrifttype",
)
CLOSING_DRIFT_SEVERITY = sa.Enum(
    "INFO",
    "WARNING",
    "CRITICAL",
    name="closingdriftseverity",
)


def _existing_tables(inspector) -> set[str]:
    return set(inspector.get_table_names())


def _existing_indexes(inspector, table_name: str) -> set[str]:
    if table_name not in _existing_tables(inspector):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str]) -> None:
    if index_name in _existing_indexes(inspector, table_name):
        return
    op.create_index(index_name, table_name, columns, unique=False)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)

    if "closing_audits" not in tables:
        op.create_table(
            "closing_audits",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("buyer_id", sa.Integer(), nullable=False),
            sa.Column("vehicle_request_id", sa.Integer(), nullable=False),
            sa.Column("quote_id", sa.Integer(), nullable=True),
            sa.Column("conversation_id", sa.Integer(), nullable=True),
            sa.Column("upload_artifact_id", sa.String(), nullable=True),
            sa.Column("document_type", CLOSING_DOCUMENT_TYPE, nullable=False),
            sa.Column("status", CLOSING_AUDIT_STATUS, nullable=False),
            sa.Column("expected_total_otd", sa.Float(), nullable=True),
            sa.Column("detected_total_due", sa.Float(), nullable=True),
            sa.Column("detected_cash_due", sa.Float(), nullable=True),
            sa.Column("detected_monthly_payment", sa.Float(), nullable=True),
            sa.Column("detected_apr", sa.Float(), nullable=True),
            sa.Column("detected_term_months", sa.Integer(), nullable=True),
            sa.Column("detected_down_payment", sa.Float(), nullable=True),
            sa.Column("detected_trade_allowance", sa.Float(), nullable=True),
            sa.Column("detected_trade_payoff", sa.Float(), nullable=True),
            sa.Column("detected_doc_fee", sa.Float(), nullable=True),
            sa.Column("detected_tax", sa.Float(), nullable=True),
            sa.Column("detected_title_registration", sa.Float(), nullable=True),
            sa.Column("detected_add_ons_total", sa.Float(), nullable=True),
            sa.Column("detected_other_fees_total", sa.Float(), nullable=True),
            sa.Column("material_drift", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("drift_summary", sa.Text(), nullable=True),
            sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0"),
            sa.Column("needs_buyer_review", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("raw_parser_output", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
            sa.ForeignKeyConstraint(["quote_id"], ["quotes.id"]),
            sa.ForeignKeyConstraint(["upload_artifact_id"], ["artifacts.id"]),
            sa.ForeignKeyConstraint(["vehicle_request_id"], ["vehicle_requests.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    tables = _existing_tables(inspector)
    if "closing_drift_items" not in tables:
        op.create_table(
            "closing_drift_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("closing_audit_id", sa.Integer(), nullable=False),
            sa.Column("drift_type", CLOSING_DRIFT_TYPE, nullable=False),
            sa.Column("label", sa.String(), nullable=False),
            sa.Column("explanation", sa.Text(), nullable=True),
            sa.Column("expected_amount", sa.Float(), nullable=True),
            sa.Column("detected_amount", sa.Float(), nullable=True),
            sa.Column("delta_amount", sa.Float(), nullable=True),
            sa.Column("expected_value", sa.String(), nullable=True),
            sa.Column("observed_value", sa.String(), nullable=True),
            sa.Column("delta_value", sa.String(), nullable=True),
            sa.Column("severity", CLOSING_DRIFT_SEVERITY, nullable=False),
            sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("approval_gate_id", sa.Integer(), nullable=True),
            sa.Column("evidence_text", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["approval_gate_id"], ["approval_gates.id"]),
            sa.ForeignKeyConstraint(["closing_audit_id"], ["closing_audits.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    for table_name, index_name, columns in (
        ("closing_audits", "ix_closing_audits_buyer_id", ["buyer_id"]),
        ("closing_audits", "ix_closing_audits_vehicle_request_id", ["vehicle_request_id"]),
        ("closing_audits", "ix_closing_audits_quote_id", ["quote_id"]),
        ("closing_audits", "ix_closing_audits_conversation_id", ["conversation_id"]),
        ("closing_audits", "ix_closing_audits_upload_artifact_id", ["upload_artifact_id"]),
        ("closing_audits", "ix_closing_audits_status", ["status"]),
        ("closing_drift_items", "ix_closing_drift_items_closing_audit_id", ["closing_audit_id"]),
        ("closing_drift_items", "ix_closing_drift_items_approval_gate_id", ["approval_gate_id"]),
    ):
        _create_index_if_missing(inspector, table_name, index_name, columns)
        inspector = sa.inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table_name, index_name in (
        ("closing_drift_items", "ix_closing_drift_items_approval_gate_id"),
        ("closing_drift_items", "ix_closing_drift_items_closing_audit_id"),
        ("closing_audits", "ix_closing_audits_status"),
        ("closing_audits", "ix_closing_audits_upload_artifact_id"),
        ("closing_audits", "ix_closing_audits_conversation_id"),
        ("closing_audits", "ix_closing_audits_quote_id"),
        ("closing_audits", "ix_closing_audits_vehicle_request_id"),
        ("closing_audits", "ix_closing_audits_buyer_id"),
    ):
        if index_name in _existing_indexes(inspector, table_name):
            op.drop_index(index_name, table_name=table_name)
            inspector = sa.inspect(bind)

    tables = _existing_tables(inspector)
    if "closing_drift_items" in tables:
        op.drop_table("closing_drift_items")
    inspector = sa.inspect(bind)
    if "closing_audits" in _existing_tables(inspector):
        op.drop_table("closing_audits")

    if bind.dialect.name == "postgresql":
        CLOSING_DRIFT_SEVERITY.drop(bind, checkfirst=True)
        CLOSING_DRIFT_TYPE.drop(bind, checkfirst=True)
        CLOSING_AUDIT_STATUS.drop(bind, checkfirst=True)
        CLOSING_DOCUMENT_TYPE.drop(bind, checkfirst=True)
