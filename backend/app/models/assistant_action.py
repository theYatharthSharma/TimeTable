import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey, String, Text, func, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base, TimestampMixin, UUIDPKMixin


class AssistantAction(UUIDPKMixin, TimestampMixin, Base):
    """What the assistant proposed and what the user did with it. Doubles as the audit log.

    status: needs_input | pending | confirmed | cancelled | expired | failed
    """

    __tablename__ = "assistant_actions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(20), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    original_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    executed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result_text: Mapped[str | None] = mapped_column(Text, nullable=True)


async def claim_for_execution(db: AsyncSession, action_id: uuid.UUID, user_id: uuid.UUID) -> AssistantAction | None:
    """Atomically move one of the caller's own, unexpired, pending actions to 'confirmed'.

    One UPDATE decides the winner, so a double click or a retry can never run an action twice.
    Returns None when the action is unknown, someone else's, not pending, or expired.
    """
    stmt = (
        update(AssistantAction)
        .where(
            AssistantAction.id == action_id,
            AssistantAction.user_id == user_id,
            AssistantAction.status == "pending",
            AssistantAction.expires_at > func.now(),
        )
        .values(status="confirmed", executed_at=func.now())
        .returning(AssistantAction)
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    await db.commit()
    return row
