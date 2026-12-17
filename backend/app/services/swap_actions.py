"""Swap-request creation and lesson options, shared by the swap endpoints and the AI
assistant so both go through exactly the same rules and notifications."""
import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.academic import Section, Standard
from app.models.subject import Subject
from app.models.swap import SwapRequest
from app.models.teacher import Teacher
from app.models.timetable import TimetableEntry
from app.models.user import User
from app.schemas.swap import ColleagueOption, LessonOption, SwapCreate, SwapOptions, SwapRequestOut
from app.services.notification_service import notify
from app.services.swap_service import SwapRejected, check_swap, describe, scope_text


def linked_teacher(user: User) -> tuple[uuid.UUID, uuid.UUID]:
    if user.teacher_profile_id is None or user.school_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is not linked to a teacher profile.")
    return user.teacher_profile_id, user.school_id


async def snapshots(db: AsyncSession, entries: list[TimetableEntry]) -> dict[uuid.UUID, dict]:
    sections = {
        sid: f"{std} – {name}" for sid, name, std in (
            await db.execute(
                select(Section.id, Section.name, Standard.name)
                .join(Standard, Standard.id == Section.standard_id)
                .where(Section.id.in_({e.section_id for e in entries}))
            )
        ).all()
    }
    subjects = dict(
        (await db.execute(select(Subject.id, Subject.name).where(Subject.id.in_({e.subject_id for e in entries})))).all()
    )
    return {
        e.id: {"day": e.day.value, "period": e.period, "section_label": sections[e.section_id], "subject_name": subjects[e.subject_id]}
        for e in entries
    }


async def teacher_user_ids(db: AsyncSession, teacher_id: uuid.UUID) -> list[uuid.UUID]:
    return list((await db.execute(
        select(User.id).where(User.teacher_profile_id == teacher_id, User.is_active.is_(True))
    )).scalars().all())


def to_out(req: SwapRequest, requester: str, target: str, me: uuid.UUID) -> SwapRequestOut:
    return SwapRequestOut(
        id=req.id, direction="outgoing" if req.requester_teacher_id == me else "incoming",
        requester_name=requester, target_name=target,
        requester_lesson=req.requester_lesson, target_lesson=req.target_lesson,
        scope=req.scope, effective_date=req.effective_date, message=req.message,
        status=req.status, created_at=req.created_at, responded_at=req.responded_at,
    )


async def get_swap_options(db: AsyncSession, user: User) -> SwapOptions:
    """My lessons and every colleague's lessons (to pick a swap from)."""
    me, school_id = linked_teacher(user)
    rows = (
        await db.execute(
            select(TimetableEntry, Section.name, Standard.name, Subject.name, Teacher.name)
            .join(Section, Section.id == TimetableEntry.section_id)
            .join(Standard, Standard.id == TimetableEntry.standard_id)
            .join(Subject, Subject.id == TimetableEntry.subject_id)
            .join(Teacher, Teacher.id == TimetableEntry.teacher_id)
            .where(TimetableEntry.school_id == school_id, TimetableEntry.is_locked.is_(False))
            .order_by(Teacher.name, TimetableEntry.day, TimetableEntry.period)
        )
    ).all()
    mine: list[LessonOption] = []
    others: dict[uuid.UUID, ColleagueOption] = {}
    for entry, section, standard, subject, teacher_name in rows:
        lesson = LessonOption(
            entry_id=entry.id, day=entry.day.value, period=entry.period,
            section_label=f"{standard} – {section}", subject_name=subject,
        )
        if entry.teacher_id == me:
            mine.append(lesson)
        else:
            others.setdefault(entry.teacher_id, ColleagueOption(id=entry.teacher_id, name=teacher_name, lessons=[])).lessons.append(lesson)
    return SwapOptions(my_lessons=mine, colleagues=list(others.values()))


async def create_swap(db: AsyncSession, user: User, body: SwapCreate) -> SwapRequestOut:
    me, school_id = linked_teacher(user)
    mine = (await db.execute(select(TimetableEntry).where(
        TimetableEntry.id == body.my_entry_id, TimetableEntry.school_id == school_id, TimetableEntry.teacher_id == me
    ))).scalar_one_or_none()
    theirs = (await db.execute(select(TimetableEntry).where(
        TimetableEntry.id == body.target_entry_id, TimetableEntry.school_id == school_id
    ))).scalar_one_or_none()
    if mine is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Choose one of your own lessons.")
    if theirs is None or theirs.teacher_id == me:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Choose a lesson taught by a colleague.")

    duplicate = (await db.execute(select(SwapRequest.id).where(
        SwapRequest.status == "pending",
        or_(
            (SwapRequest.requester_entry_id == mine.id) & (SwapRequest.target_entry_id == theirs.id),
            (SwapRequest.requester_entry_id == theirs.id) & (SwapRequest.target_entry_id == mine.id),
        ),
    ).limit(1))).first()
    if duplicate:
        raise HTTPException(status.HTTP_409_CONFLICT, "A request for these two lessons is already pending.")

    try:
        await check_swap(db, school_id, mine, theirs, body.scope, body.date)
    except SwapRejected as e:
        raise HTTPException(e.status_code, str(e)) from e

    snaps = await snapshots(db, [mine, theirs])
    names = dict((await db.execute(select(Teacher.id, Teacher.name).where(Teacher.id.in_([me, theirs.teacher_id])))).all())
    req = SwapRequest(
        school_id=school_id, requester_teacher_id=me, target_teacher_id=theirs.teacher_id,
        requester_entry_id=mine.id, target_entry_id=theirs.id,
        requester_lesson=snaps[mine.id], target_lesson=snaps[theirs.id],
        scope=body.scope, effective_date=body.date, message=(body.message or "").strip() or None, status="pending",
    )
    db.add(req)
    await db.flush()
    notify(
        db, await teacher_user_ids(db, theirs.teacher_id), category="timetable", title="Swap request",
        message=f"{names[me]} asks to swap: you take {describe(snaps[mine.id])}, they take "
                f"{describe(snaps[theirs.id])} ({scope_text(req)})."
                + (f" Note: {req.message}" if req.message else ""),
    )
    await db.commit()
    await db.refresh(req)
    return to_out(req, names[me], names[theirs.teacher_id], me)
