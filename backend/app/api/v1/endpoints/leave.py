"""
Leave requests: a teacher applies, every active principal of the school is
notified, and a principal (or admin acting on a school) approves or rejects.
The teacher is notified of the decision. Teachers only ever see their own
requests; principals only their own school's.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_scoped_school_id, require_role
from app.db.session import get_db
from app.models.leave_request import LeaveRequest
from app.models.teacher import Teacher
from app.models.user import User, UserRole
from app.schemas.leave import LeaveDecision, LeaveRequestCreate, LeaveRequestOut, LeaveStatus
from app.services.leave_actions import (
    create_leave,
    dates_text,
    get_teacher_name,
    linked_teacher,
    to_out,
)
from app.services.notification_service import notify

router = APIRouter(prefix="/leave-requests", tags=["Leave Requests"])


@router.post("", response_model=LeaveRequestOut, status_code=status.HTTP_201_CREATED)
async def create_leave_request(
    body: LeaveRequestCreate,
    current_user: User = Depends(require_role(UserRole.TEACHER)),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestOut:
    return await create_leave(db, current_user, body)


@router.get("/mine", response_model=list[LeaveRequestOut])
async def list_my_requests(
    current_user: User = Depends(require_role(UserRole.TEACHER)),
    db: AsyncSession = Depends(get_db),
) -> list[LeaveRequestOut]:
    teacher_id, _ = linked_teacher(current_user)
    name = await get_teacher_name(db, teacher_id)
    rows = (
        await db.execute(
            select(LeaveRequest).where(LeaveRequest.teacher_id == teacher_id)
            .order_by(LeaveRequest.created_at.desc())
        )
    ).scalars().all()
    return [to_out(r, name) for r in rows]


@router.post("/{request_id}/cancel", response_model=LeaveRequestOut)
async def cancel_my_request(
    request_id: uuid.UUID,
    current_user: User = Depends(require_role(UserRole.TEACHER)),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestOut:
    teacher_id, _ = linked_teacher(current_user)
    req = (
        await db.execute(
            select(LeaveRequest).where(LeaveRequest.id == request_id, LeaveRequest.teacher_id == teacher_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Leave request not found.")
    if req.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only pending requests can be cancelled (this one is {req.status}).")
    req.status = "cancelled"
    await db.commit()
    await db.refresh(req)
    return to_out(req, await get_teacher_name(db, teacher_id))


@router.get("", response_model=list[LeaveRequestOut])
async def list_school_requests(
    status_filter: LeaveStatus | None = Query(default=None, alias="status"),
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    _: User = Depends(require_role(UserRole.PRINCIPAL, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> list[LeaveRequestOut]:
    query = (
        select(LeaveRequest, Teacher.name)
        .join(Teacher, Teacher.id == LeaveRequest.teacher_id)
        .where(LeaveRequest.school_id == school_id)
        .order_by(LeaveRequest.created_at.desc())
    )
    if status_filter:
        query = query.where(LeaveRequest.status == status_filter)
    return [to_out(r, n) for r, n in (await db.execute(query)).all()]


@router.post("/{request_id}/decision", response_model=LeaveRequestOut)
async def decide_request(
    request_id: uuid.UUID,
    body: LeaveDecision,
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    current_user: User = Depends(require_role(UserRole.PRINCIPAL, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> LeaveRequestOut:
    req = (
        await db.execute(
            select(LeaveRequest).where(LeaveRequest.id == request_id, LeaveRequest.school_id == school_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Leave request not found.")
    if req.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request was already {req.status}.")

    note = (body.note or "").strip() or None
    req.status = body.decision
    req.decision_note = note
    req.decided_by_id = current_user.id
    req.decided_at = datetime.now(timezone.utc)

    teacher_user_ids = (
        await db.execute(
            select(User.id).where(User.teacher_profile_id == req.teacher_id, User.is_active.is_(True))
        )
    ).scalars().all()
    notify(
        db, teacher_user_ids, category="leave",
        title=f"Leave request {body.decision}",
        message=f"Your {req.leave_type} leave for {dates_text(req)} was {body.decision}."
        + (f" Note: {note}" if note else ""),
    )
    await db.commit()
    await db.refresh(req)
    return to_out(req, await get_teacher_name(db, req.teacher_id))
