"""
Teacher-to-teacher lesson swaps: validation, application and the
"effective timetable" (base timetable + date-specific overrides).

A swap exchanges two lessons: each teacher takes over the other's lesson (the
section and subject stay with the slot). Scope:
  permanent -> the base timetable entries change for every week
  day       -> one date only (both lessons must be on the same weekday)
  week      -> the chosen calendar week (Mon-Sat) only
Day / week swaps are stored as per-date overrides and never touch the base.
"""
import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import and_, extract, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.availability import TeacherAvailability
from app.models.swap import SwapRequest, TimetableOverride
from app.models.teacher import Teacher
from app.models.timetable import DayOfWeek, TimetableEntry
from app.schemas.timetable import TimetableEntryOut

DAYS = list(DayOfWeek)  # Monday .. Saturday


class SwapRejected(Exception):
    """A swap cannot be made / completed. `expire` marks a pending request dead."""

    def __init__(self, message: str, status_code: int = 409, expire: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.expire = expire


@dataclass(frozen=True)
class Lesson:
    id: uuid.UUID
    section_id: uuid.UUID
    period: int
    teacher_id: uuid.UUID


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def day_index(day: DayOfWeek) -> int:
    return DAYS.index(day)


def scope_text(req: SwapRequest) -> str:
    if req.scope == "permanent":
        return "permanently"
    if req.scope == "day":
        return f"for {req.effective_date.isoformat()} only"
    return f"for the week of {week_start(req.effective_date).isoformat()}"


def describe(lesson: dict) -> str:
    return f"{lesson['section_label']} {lesson['subject_name']} ({lesson['day'][:3]} P{lesson['period']})"


# ---------------------------------------------------------------------------
# Effective timetable
# ---------------------------------------------------------------------------

async def apply_week_overrides(
    db: AsyncSession, school_id: uuid.UUID, entries: list[TimetableEntry],
    week_of: date, only_teacher: uuid.UUID | None = None,
) -> list[TimetableEntryOut]:
    """Entries as they are in the week containing `week_of` (overrides applied)."""
    ws = week_start(week_of)
    rows = (
        await db.execute(
            select(TimetableOverride).where(
                TimetableOverride.school_id == school_id,
                TimetableOverride.date >= ws,
                TimetableOverride.date <= ws + timedelta(days=5),
            )
        )
    ).scalars().all()
    overridden = {(o.date, o.section_id, o.period): o.teacher_id for o in rows}

    result: list[TimetableEntryOut] = []
    for entry in entries:
        item = TimetableEntryOut.model_validate(entry)
        teacher = overridden.get((ws + timedelta(days=day_index(entry.day)), entry.section_id, entry.period))
        if teacher is not None:
            item = item.model_copy(update={"teacher_id": teacher, "is_swapped": True})
        if only_teacher is None or item.teacher_id == only_teacher:
            result.append(item)
    return result


async def _view(db: AsyncSession, school_id: uuid.UUID, day: DayOfWeek, on_date: date | None) -> list[Lesson]:
    """All lessons on a weekday: the base timetable, or one date with overrides applied."""
    entries = (
        await db.execute(
            select(TimetableEntry).where(TimetableEntry.school_id == school_id, TimetableEntry.day == day)
        )
    ).scalars().all()
    overridden: dict = {}
    if on_date is not None:
        rows = (
            await db.execute(
                select(TimetableOverride).where(
                    TimetableOverride.school_id == school_id, TimetableOverride.date == on_date
                )
            )
        ).scalars().all()
        overridden = {(o.section_id, o.period): o.teacher_id for o in rows}
    return [Lesson(e.id, e.section_id, e.period, overridden.get((e.section_id, e.period), e.teacher_id)) for e in entries]


# ---------------------------------------------------------------------------
# Rules (same availability / limit semantics as timetable generation)
# ---------------------------------------------------------------------------

def _available(teacher: Teacher, avail: TeacherAvailability | None, day: DayOfWeek, period: int) -> bool:
    working = teacher.working_days or []
    if working and day.value not in working:
        return False
    if avail:
        grid = (avail.schedule or {}).get(day.value, {})
        if grid.get(str(period)) is False or grid.get(period) is False:
            return False
    return True


def _limit(teacher: Teacher, avail: TeacherAvailability | None) -> int:
    limit = teacher.max_periods_per_day or 0
    if avail and avail.max_periods_per_day:
        limit = min(limit, avail.max_periods_per_day) if limit else avail.max_periods_per_day
    return limit


def resolve_dates(scope: str, effective_date: date | None, a: TimetableEntry, b: TimetableEntry) -> tuple[date | None, date | None]:
    """The calendar date each lesson is affected on (None, None for permanent)."""
    if scope == "permanent":
        return None, None
    if effective_date is None:
        raise SwapRejected("Choose the date for this swap.", 422)
    if scope == "day":
        if a.day != b.day:
            raise SwapRejected(
                "A one-day swap needs both lessons on the same weekday. "
                "Choose 'This week only' or 'Permanent' instead.", 422,
            )
        if effective_date.weekday() != day_index(a.day):
            raise SwapRejected(f"Pick a date that falls on a {a.day.value}.", 422)
        date_a = date_b = effective_date
    else:
        ws = week_start(effective_date)
        date_a = ws + timedelta(days=day_index(a.day))
        date_b = ws + timedelta(days=day_index(b.day))
    if min(date_a, date_b) < date.today():
        raise SwapRejected(
            "That date has already passed. Choose today or a later date, "
            "or a later week / 'Permanent'.", 422, expire=True,
        )
    return date_a, date_b


async def check_swap(
    db: AsyncSession, school_id: uuid.UUID, a: TimetableEntry, b: TimetableEntry,
    scope: str, effective_date: date | None,
) -> tuple[date | None, date | None]:
    """Raise SwapRejected unless exchanging the teachers of lessons a and b is valid."""
    if a.is_locked or b.is_locked:
        raise SwapRejected("Locked lessons can't be swapped.")
    if a.teacher_id == b.teacher_id:
        raise SwapRejected("Both lessons are taught by the same teacher.", 422)

    date_a, date_b = resolve_dates(scope, effective_date, a, b)

    # A lesson can only be swapped once per date; permanent changes can't
    # collide with a scheduled temporary swap.
    if scope == "permanent":
        def same_slot(e: TimetableEntry):
            return and_(
                TimetableOverride.section_id == e.section_id,
                TimetableOverride.period == e.period,
                extract("isodow", TimetableOverride.date) == day_index(e.day) + 1,  # same weekday
            )

        clash = and_(TimetableOverride.date >= date.today(), or_(same_slot(a), same_slot(b)))
        message = "One of these lessons has a temporary swap scheduled, so it can't be changed permanently yet."
    else:
        clash = or_(
            and_(TimetableOverride.section_id == a.section_id, TimetableOverride.period == a.period, TimetableOverride.date == date_a),
            and_(TimetableOverride.section_id == b.section_id, TimetableOverride.period == b.period, TimetableOverride.date == date_b),
        )
        message = "One of these lessons is already swapped on that date."
    if (await db.execute(select(TimetableOverride.id).where(TimetableOverride.school_id == school_id, clash).limit(1))).first():
        raise SwapRejected(message)

    view_a = await _view(db, school_id, a.day, date_a)
    view_b = view_a if (a.day == b.day and date_a == date_b) else await _view(db, school_id, b.day, date_b)

    teachers = {
        t.id: t for t in (await db.execute(select(Teacher).where(Teacher.id.in_([a.teacher_id, b.teacher_id])))).scalars()
    }
    avails = {
        v.teacher_id: v for v in (
            await db.execute(select(TeacherAvailability).where(TeacherAvailability.teacher_id.in_([a.teacher_id, b.teacher_id])))
        ).scalars()
    }
    ta, tb = teachers[a.teacher_id], teachers[b.teacher_id]  # ta teaches a now; tb teaches b now

    # tb takes lesson a; ta takes lesson b.
    for taker, entry, view, other in ((tb, a, view_a, b), (ta, b, view_b, a)):
        if any(l.teacher_id == taker.id and l.period == entry.period and l.id != other.id for l in view):
            raise SwapRejected(f"{taker.name} already has a lesson on {entry.day.value} period {entry.period}.")
        if not _available(taker, avails.get(taker.id), entry.day, entry.period):
            raise SwapRejected(f"{taker.name} isn't available on {entry.day.value} period {entry.period}.")
        load = sum(1 for l in view if l.teacher_id == taker.id) + 1 - (1 if any(l.id == other.id for l in view) else 0)
        limit = _limit(taker, avails.get(taker.id))
        if limit and load > limit:
            raise SwapRejected(f"{taker.name} would exceed their daily limit of {limit} periods on {entry.day.value}.")

    return date_a, date_b


def apply_swap(
    db: AsyncSession, school_id: uuid.UUID, req: SwapRequest, a: TimetableEntry, b: TimetableEntry,
    date_a: date | None, date_b: date | None,
) -> None:
    """Permanent: swap the base teachers. Day / week: record per-date overrides."""
    ta, tb = a.teacher_id, b.teacher_id
    if req.scope == "permanent":
        a.teacher_id, b.teacher_id = tb, ta
        return
    db.add_all([
        TimetableOverride(school_id=school_id, swap_request_id=req.id, date=date_a,
                          section_id=a.section_id, period=a.period, teacher_id=tb),
        TimetableOverride(school_id=school_id, swap_request_id=req.id, date=date_b,
                          section_id=b.section_id, period=b.period, teacher_id=ta),
    ])
