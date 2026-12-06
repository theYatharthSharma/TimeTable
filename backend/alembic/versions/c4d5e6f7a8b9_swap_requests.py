"""teacher swap requests and timetable overrides

Revision ID: c4d5e6f7a8b9
Revises: b7c1d2e3f4a5
Create Date: 2026-12-06 00:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c4d5e6f7a8b9"
down_revision = "b7c1d2e3f4a5"
branch_labels = None
depends_on = None


def _ts():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    # Guarded: init_db's create_all may already have created these tables.
    existing = sa.inspect(op.get_bind()).get_table_names()
    uuid_col = lambda name, nullable=False: sa.Column(name, postgresql.UUID(as_uuid=True), nullable=nullable)

    if "swap_requests" not in existing:
        op.create_table(
            "swap_requests",
            uuid_col("id"), uuid_col("school_id"), uuid_col("requester_teacher_id"), uuid_col("target_teacher_id"),
            uuid_col("requester_entry_id", True), uuid_col("target_entry_id", True),
            sa.Column("requester_lesson", postgresql.JSONB(), nullable=False),
            sa.Column("target_lesson", postgresql.JSONB(), nullable=False),
            sa.Column("scope", sa.String(length=12), nullable=False),
            sa.Column("effective_date", sa.Date(), nullable=True),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
            *_ts(),
            sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["requester_teacher_id"], ["teachers.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["target_teacher_id"], ["teachers.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["requester_entry_id"], ["timetable_entries.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["target_entry_id"], ["timetable_entries.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_swap_requests_requester_teacher_id", "swap_requests", ["requester_teacher_id"])
        op.create_index("ix_swap_requests_target_teacher_id", "swap_requests", ["target_teacher_id"])
        op.create_index("ix_swap_school_status", "swap_requests", ["school_id", "status"])

    if "timetable_overrides" not in existing:
        op.create_table(
            "timetable_overrides",
            uuid_col("id"), uuid_col("school_id"), uuid_col("swap_request_id"),
            sa.Column("date", sa.Date(), nullable=False),
            uuid_col("section_id"),
            sa.Column("period", sa.Integer(), nullable=False),
            uuid_col("teacher_id"),
            *_ts(),
            sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["swap_request_id"], ["swap_requests.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["teacher_id"], ["teachers.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("section_id", "date", "period", name="uq_override_slot_date"),
        )
        op.create_index("ix_timetable_overrides_swap_request_id", "timetable_overrides", ["swap_request_id"])
        op.create_index("ix_override_school_date", "timetable_overrides", ["school_id", "date"])


def downgrade() -> None:
    op.drop_table("timetable_overrides")
    op.drop_table("swap_requests")
