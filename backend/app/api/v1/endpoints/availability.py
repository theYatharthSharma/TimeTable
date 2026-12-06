"""
Viewing: admin/principal see every teacher in their school; a teacher sees only
their own grid. Editing: own grid always; anyone else's requires the
MANAGE_TEACHER_AVAILABILITY feature grant (admin always passes).
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_scoped_school_id
from app.core.permissions import FeatureCode
from app.db.session import get_db
from app.models.availability import TeacherAvailability
from app.models.teacher import Teacher
from app.models.user import User, UserRole
from app.schemas.availability import AvailabilityOut, AvailabilityUpdate
from app.services.permission_service import user_has_feature

router = APIRouter(prefix="/availability", tags=["teacher availability"])


async def _get_or_create(
    db: AsyncSession,
    teacher_id: uuid.UUID,
    max_periods: int = 5,
) -> TeacherAvailability:
    result = await db.execute(
        select(TeacherAvailability).where(
            TeacherAvailability.teacher_id == teacher_id
        )
    )
    record = result.scalar_one_or_none()

    if record is None:
        record = TeacherAvailability(
            teacher_id=teacher_id,
            max_periods_per_day=max_periods,
            schedule={},
        )
        db.add(record)
        await db.commit()
        await db.refresh(record)

    return record

async def _load_teacher(db: AsyncSession, teacher_id: uuid.UUID, school_id: uuid.UUID) -> Teacher:
    teacher = await db.get(Teacher, teacher_id)
    if teacher is None or teacher.school_id != school_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Teacher not found.")
    return teacher


def _is_self(user: User, teacher_id: uuid.UUID) -> bool:
    return user.role == UserRole.TEACHER and user.teacher_profile_id == teacher_id


async def _can_edit(db: AsyncSession, user: User, teacher_id: uuid.UUID) -> bool:
    """Own grid, or the manage_teacher_availability grant (admin always passes)."""
    return _is_self(user, teacher_id) or await user_has_feature(
        db, user=user, feature_code=FeatureCode.MANAGE_TEACHER_AVAILABILITY.value
    )


def _can_view(user: User, teacher_id: uuid.UUID) -> bool:
    """Admin and principals (school already enforced by get_scoped_school_id) see every
    teacher in the school; a teacher sees only their own grid. No grant needed to view."""
    return user.role in (UserRole.ADMIN, UserRole.PRINCIPAL) or _is_self(user, teacher_id)


def _out(record: TeacherAvailability, can_edit: bool) -> AvailabilityOut:
    return AvailabilityOut(
        teacher_id=record.teacher_id,
        max_periods_per_day=record.max_periods_per_day,
        schedule=record.schedule or {},
        can_edit=can_edit,
    )


@router.get("/{teacher_id}", response_model=AvailabilityOut)
async def get_availability(
    teacher_id: uuid.UUID,
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AvailabilityOut:
    await _load_teacher(db, teacher_id, school_id)
    if not _can_view(current_user, teacher_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only view your own availability.")
    can_edit = await _can_edit(db, current_user, teacher_id)
    if can_edit:
        return _out(await _get_or_create(db, teacher_id), True)
    # Read-only viewer: never write on a GET; show defaults if no row exists yet.
    record = (
        await db.execute(select(TeacherAvailability).where(TeacherAvailability.teacher_id == teacher_id))
    ).scalar_one_or_none()
    if record is None:
        return AvailabilityOut(teacher_id=teacher_id, max_periods_per_day=5, schedule={}, can_edit=False)
    return _out(record, False)


@router.put("/{teacher_id}", response_model=AvailabilityOut)
async def update_availability(
    teacher_id: uuid.UUID,
    body: AvailabilityUpdate,
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AvailabilityOut:
    await _load_teacher(db, teacher_id, school_id)
    if not await _can_edit(db, current_user, teacher_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You need the 'manage_teacher_availability' permission to edit another teacher's availability.",
        )
    record = await _get_or_create(db, teacher_id)
    record.schedule = body.schedule
    if body.max_periods_per_day is not None:
        record.max_periods_per_day = body.max_periods_per_day
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return _out(record, True)
