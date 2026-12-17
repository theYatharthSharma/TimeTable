"""Leave-request creation, shared by the leave endpoint and the AI assistant so
both go through exactly the same rules and notifications."""
import uuid
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.leave_request import LeaveRequest
from app.models.teacher import Teacher
from app.models.user import User, UserRole
from app.schemas.leave import LeaveRequestCreate, LeaveRequestOut
from app.services.notification_service import notify


def to_out(req: LeaveRequest, teacher_name: str) -> LeaveRequestOut:
    return LeaveRequestOut(
        id=req.id, teacher_id=req.teacher_id, teacher_name=teacher_name,
        leave_type=req.leave_type, start_date=req.start_date, end_date=req.end_date,
        reason=req.reason, status=req.status, decision_note=req.decision_note,
        decided_at=req.decided_at, created_at=req.created_at,
    )


def dates_text(req: LeaveRequest) -> str:
    if req.start_date == req.end_date:
        return req.start_date.isoformat()
    return f"{req.start_date.isoformat()} to {req.end_date.isoformat()}"


async def get_teacher_name(db: AsyncSession, teacher_id: uuid.UUID) -> str:
    name = (await db.execute(select(Teacher.name).where(Teacher.id == teacher_id))).scalar_one_or_none()
    return name or "Teacher"


def linked_teacher(user: User) -> tuple[uuid.UUID, uuid.UUID]:
    if user.teacher_profile_id is None or user.school_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is not linked to a teacher profile.")
    return user.teacher_profile_id, user.school_id


async def create_leave(db: AsyncSession, user: User, body: LeaveRequestCreate) -> LeaveRequestOut:
    teacher_id, school_id = linked_teacher(user)

    if body.end_date < date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Leave cannot end in the past.")

    overlap = (
        await db.execute(
            select(LeaveRequest.id).where(
                LeaveRequest.teacher_id == teacher_id,
                LeaveRequest.status.in_(("pending", "approved")),
                LeaveRequest.start_date <= body.end_date,
                LeaveRequest.end_date >= body.start_date,
            ).limit(1)
        )
    ).first()
    if overlap:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "You already have a pending or approved leave request overlapping these dates.",
        )

    req = LeaveRequest(
        school_id=school_id, teacher_id=teacher_id, leave_type=body.leave_type,
        start_date=body.start_date, end_date=body.end_date, reason=body.reason, status="pending",
    )
    db.add(req)

    principal_ids = (
        await db.execute(
            select(User.id).where(
                User.school_id == school_id, User.role == UserRole.PRINCIPAL, User.is_active.is_(True)
            )
        )
    ).scalars().all()
    name = await get_teacher_name(db, teacher_id)
    notify(
        db, principal_ids, category="leave", title="New leave request",
        message=f"{name} requested {body.leave_type} leave for {dates_text(req)}.",
    )
    await db.commit()
    await db.refresh(req)
    return to_out(req, name)
