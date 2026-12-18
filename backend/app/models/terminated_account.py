import datetime as dt
import uuid

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class TerminatedAccount(Base):
    """Anonymous marker left when a teacher's account is deleted: just the old user id and who did it.

    It holds no name or email. Its only job is to let a still-signed-in browser learn *why* it was
    signed out ("terminated by the principal"). Rows are removed once no token of that user can be valid.
    """

    __tablename__ = "terminated_accounts"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    terminated_by: Mapped[str] = mapped_column(String(20), nullable=False)  # "admin" | "principal"
    terminated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
