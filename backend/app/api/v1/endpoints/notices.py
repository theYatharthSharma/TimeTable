"""Notices: a principal publishes an announcement to the teachers of their school."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_role
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.notice import NoticeCreate, NoticeOut
from app.services.notice_service import publish_notice

router = APIRouter(prefix="/notices", tags=["Notices"])


@router.post("", response_model=NoticeOut, status_code=status.HTTP_201_CREATED)
async def create_notice(
    body: NoticeCreate,
    current_user: User = Depends(require_role(UserRole.PRINCIPAL)),
    db: AsyncSession = Depends(get_db),
) -> NoticeOut:
    return await publish_notice(db, current_user, body.title, body.body)
