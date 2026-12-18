"""terminated accounts

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-17 00:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f7a8b9c0d1e2"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Guarded: init_db's create_all may already have created this table.
    if "terminated_accounts" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "terminated_accounts",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("terminated_by", sa.String(length=20), nullable=False),
        sa.Column("terminated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index("ix_terminated_accounts_terminated_at", "terminated_accounts", ["terminated_at"])


def downgrade() -> None:
    op.drop_index("ix_terminated_accounts_terminated_at", table_name="terminated_accounts")
    op.drop_table("terminated_accounts")
