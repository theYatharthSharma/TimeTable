import uuid
from collections.abc import Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification


def notify(
    db: AsyncSession,
    user_ids: Iterable[uuid.UUID],
    *,
    category: str,
    title: str,
    message: str,
) -> None:
    """Queue one notification per user. The caller commits, so the notification
    and the change that caused it are saved atomically."""
    for user_id in user_ids:
        db.add(Notification(user_id=user_id, category=category, title=title, message=message))
