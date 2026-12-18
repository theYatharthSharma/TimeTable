"""Permanently removing accounts, and telling a deleted person's browser why it was signed out."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.teacher import Teacher
from app.models.terminated_account import TerminatedAccount
from app.models.user import User, UserRole


async def terminate_teacher(db: AsyncSession, teacher: Teacher, actor: User) -> None:
    """Delete the teacher profile AND the login account. Everything attached to them (notifications,
    permission grants, leave and swap requests, availability, timetable lessons) goes with them
    through the database's ON DELETE CASCADE rules."""
    teacher_id = teacher.id
    login_id = (
        await db.execute(select(User.id).where(User.teacher_profile_id == teacher_id))
    ).scalar_one_or_none()

    if login_id is not None:
        # Markers only matter while a token of that user could still be valid; drop the stale ones.
        keep_for = timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES) + timedelta(days=1)
        await db.execute(delete(TerminatedAccount).where(TerminatedAccount.terminated_at < datetime.now(timezone.utc) - keep_for))
        db.add(TerminatedAccount(user_id=login_id, terminated_by="admin" if actor.role == UserRole.ADMIN else "principal"))
        await db.execute(delete(User).where(User.id == login_id))
    await db.execute(delete(Teacher).where(Teacher.id == teacher_id))
    await db.commit()


async def terminated_error(db: AsyncSession, user_id: uuid.UUID) -> HTTPException | None:
    """A 401 that carries the reason, if this (now missing) user was deliberately deleted."""
    marker = await db.get(TerminatedAccount, user_id)
    if marker is None:
        return None
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail={"code": "account_terminated", "message": f"Your account has been terminated by the {marker.terminated_by}."},
        headers={"WWW-Authenticate": "Bearer"},
    )
