"""Publishing a notice: store it and notify every active teacher of the school.
Shared by the /notices endpoint and the AI assistant."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notice import Notice
from app.models.user import User, UserRole
from app.schemas.notice import NoticeOut
from app.services.notification_service import notify


async def publish_notice(db: AsyncSession, author: User, title: str, body: str) -> NoticeOut:
    if author.role != UserRole.PRINCIPAL or author.school_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a school principal can publish notices.")
    title = title.strip() or "Notice"
    body = body.strip()

    notice = Notice(school_id=author.school_id, author_id=author.id, title=title, body=body)
    db.add(notice)
    recipients = (
        await db.execute(
            select(User.id).where(
                User.school_id == author.school_id,
                User.role == UserRole.TEACHER,
                User.is_active.is_(True),
            )
        )
    ).scalars().all()
    notify(db, recipients, category="notice", title=title, message=body)
    await db.commit()
    await db.refresh(notice)
    return NoticeOut(
        id=notice.id, title=notice.title, body=notice.body,
        created_at=notice.created_at, recipient_count=len(recipients),
    )
