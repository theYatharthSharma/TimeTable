
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_scoped_school_id,
    require_feature,
)
from app.core.permissions import FeatureCode
from app.db.session import get_db
from app.models.availability import TeacherAvailability
from app.models.school import School
from app.models.subject import Subject
from app.models.teacher import Teacher
from app.models.timetable import DayOfWeek, TimetableEntry
from app.models.user import User, UserRole
from app.schemas.timetable import (
    GenerationConfig,
    TimetableEntryOut,
    TimetableEntryUpdate,
)
from app.services.swap_service import apply_week_overrides
from app.services.timetable_generation_service import (
    TimetableGenerationError,
    generate_timetable as run_timetable_generation,
)

router = APIRouter(prefix="/timetable", tags=["timetable"])


def _parse_day(day: str) -> DayOfWeek:
    try:
        return DayOfWeek(day)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid day.") from None


async def _require_school_refs(
    db: AsyncSession, school_id: uuid.UUID, teacher_id: uuid.UUID, subject_id: uuid.UUID
) -> None:
    """Ids come from the request body, so prove they belong to the caller's school."""
    teacher = await db.get(Teacher, teacher_id)
    if teacher is None or teacher.school_id != school_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Teacher not found.")
    subject = await db.get(Subject, subject_id)
    if subject is None or subject.school_id != school_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subject not found.")


# ============================================================
# LIST TIMETABLE ENTRIES
# ============================================================

@router.get("", response_model=list[TimetableEntryOut])
async def list_entries(
    section_id: uuid.UUID | None = None,
    teacher_id: uuid.UUID | None = None,
    week_of: date | None = None,
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list:
    """
    Return timetable entries for the selected school.

    Teachers can only view their own timetable.
    Principals and admins retain their existing school-scoped access.

    Optional filters:
    - section_id
    - teacher_id
    """

    stmt = select(TimetableEntry).where(
        TimetableEntry.school_id == school_id
    )

    # --------------------------------------------------------
    # Enforce teacher-specific access
    # --------------------------------------------------------

    if current_user.role == UserRole.TEACHER:
        if current_user.teacher_profile_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Your account is not linked to a teacher profile."
                ),
            )

        # A teacher cannot request another teacher's timetable.
        if (
            teacher_id is not None
            and teacher_id != current_user.teacher_profile_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only view your own timetable.",
            )

        # With week_of, filtering happens after overrides are applied.
        if week_of is None:
            stmt = stmt.where(
                TimetableEntry.teacher_id
                == current_user.teacher_profile_id
            )

    elif teacher_id is not None and week_of is None:
        # Preserve filtering for principals and admins.
        stmt = stmt.where(
            TimetableEntry.teacher_id == teacher_id
        )

    # --------------------------------------------------------
    # Apply optional section filter
    # --------------------------------------------------------

    if section_id is not None:
        stmt = stmt.where(
            TimetableEntry.section_id == section_id
        )

    stmt = stmt.order_by(
        TimetableEntry.section_id,
        TimetableEntry.day,
        TimetableEntry.period,
    )

    result = await db.execute(stmt)
    entries = list(result.scalars().all())

    if week_of is None:
        return entries

    # The timetable as it is in that calendar week: day / week swaps applied.
    return await apply_week_overrides(
        db, school_id, entries, week_of,
        only_teacher=(
            current_user.teacher_profile_id
            if current_user.role == UserRole.TEACHER
            else teacher_id
        ),
    )


# ============================================================
# EDIT / UPSERT TIMETABLE ENTRY
# ============================================================

@router.put(
    "/{section_id}/{day}/{period}",
    response_model=TimetableEntryOut,
    dependencies=[
        Depends(
            require_feature(FeatureCode.EDIT_TIMETABLE)
        )
    ],
)
async def upsert_entry(
    section_id: uuid.UUID,
    day: str,
    period: int,
    body: TimetableEntryUpdate,
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    db: AsyncSession = Depends(get_db),
) -> TimetableEntry:
    """
    Update an existing timetable slot.

    Hard constraints:
    - Teacher cannot teach another section at the same time.
    - Teacher cannot be unavailable at the selected slot.
    """

    # --------------------------------------------------------
    # Validate period
    # --------------------------------------------------------

    if period <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Period must be greater than 0.",
        )

    day_enum = _parse_day(day)
    await _require_school_refs(db, school_id, body.teacher_id, body.subject_id)

    # --------------------------------------------------------
    # Find existing timetable entry
    # --------------------------------------------------------

    existing = await db.execute(
        select(TimetableEntry).where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.section_id == section_id,
            TimetableEntry.day == day_enum,
            TimetableEntry.period == period,
        )
    )

    entry = existing.scalar_one_or_none()

    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "No timetable slot exists here yet — "
                "run timetable generation first."
            ),
        )

    # --------------------------------------------------------
    # Check teacher double-booking
    # --------------------------------------------------------

    conflict = await db.execute(
        select(TimetableEntry).where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.teacher_id == body.teacher_id,
            TimetableEntry.day == day_enum,
            TimetableEntry.period == period,
            TimetableEntry.section_id != section_id,
        )
    )

    if conflict.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This teacher is already assigned to another "
                "section at this day/period."
            ),
        )

    # --------------------------------------------------------
    # Check teacher availability within this school
    # --------------------------------------------------------

    avail = await db.execute(
        select(TeacherAvailability).where(
            TeacherAvailability.teacher_id == body.teacher_id
        )
    )

    availability = avail.scalar_one_or_none()

    if availability:
        schedule = availability.schedule or {}
        day_schedule = schedule.get(day_enum.value, {})

        is_unavailable = (
            day_schedule.get(str(period)) is False
            or day_schedule.get(period) is False
        )

        if is_unavailable:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This teacher has marked themselves "
                    "unavailable for this day/period."
                ),
            )

    # --------------------------------------------------------
    # Update entry
    # --------------------------------------------------------

    entry.subject_id = body.subject_id
    entry.teacher_id = body.teacher_id

    db.add(entry)

    await db.commit()
    await db.refresh(entry)

    return entry


# ============================================================
# GENERATE TIMETABLE
# ============================================================

@router.post(
    "/generate",
    response_model=list[TimetableEntryOut],
    dependencies=[
        Depends(
            require_feature(FeatureCode.GENERATE_TIMETABLE)
        )
    ],
)
async def generate_timetable(
    config: GenerationConfig,
    school_id: uuid.UUID = Depends(get_scoped_school_id),
    db: AsyncSession = Depends(get_db),
) -> list[TimetableEntry]:
    """
    Generate or regenerate a timetable using the backend
    constraint-aware scheduling engine.

    Supported scopes:
    - entire_school
    - standard
    - section
    """

    # --------------------------------------------------------
    # Find school
    # --------------------------------------------------------

    school_result = await db.execute(
        select(School).where(School.id == school_id)
    )

    school = school_result.scalar_one_or_none()

    if school is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="School not found.",
        )

    # --------------------------------------------------------
    # Validate generation scope
    # --------------------------------------------------------

    valid_scopes = {
        "entire_school",
        "standard",
        "section",
    }

    if config.scope not in valid_scopes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Invalid generation scope. Expected one of: "
                "entire_school, standard, section."
            ),
        )

    # --------------------------------------------------------
    # Validate target IDs
    # --------------------------------------------------------

    if (
        config.scope == "standard"
        and config.target_standard_id is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "target_standard_id is required "
                "when scope is 'standard'."
            ),
        )

    if (
        config.scope == "section"
        and config.target_section_id is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "target_section_id is required "
                "when scope is 'section'."
            ),
        )

    # --------------------------------------------------------
    # Run generation engine
    # --------------------------------------------------------

    try:
        entries = await run_timetable_generation(
            db=db,
            school=school,
            config=config,
        )

    except TimetableGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return entries
