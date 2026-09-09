"""Add one-time PKCE grants for the native iPhone sign-in handoff."""
from alembic import op
import sqlalchemy as sa

revision = "b096ios0909"
down_revision = "a095pilot0905"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mobile_login_grants",
        sa.Column("code_hash", sa.String(64), primary_key=True),
        sa.Column("code_challenge", sa.String(43), nullable=False),
        sa.Column("buyer_id", sa.Integer(), sa.ForeignKey("buyers.id"), nullable=False),
        sa.Column("session_version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_mobile_login_grants_expires_at", "mobile_login_grants", ["expires_at"])


def downgrade():
    op.drop_index("ix_mobile_login_grants_expires_at", table_name="mobile_login_grants")
    op.drop_table("mobile_login_grants")
