"""
Teacher-to-teacher swaps. A teacher proposes exchanging two lessons with a
colleague; if the colleague accepts, the timetable changes (permanently, for one
date, or for one week) and the school's principals are notified. No principal
approval step. All access is school-scoped and limited to the two teachers.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.deps import require_role
from app.db.session import get_db
from app.models.academic import Section, Standard
from app.models.subject import Subject
from app.models.swap import SwapRequest
from app.models.teacher import Teacher
from app.models.timetable import TimetableEntry
from app.models.user import User, UserRole
from app.schemas.swap import (
    ColleagueOption, LessonOption, SwapCreate, SwapOptions, SwapRequestOut, SwapRespond,
)
from app.services.notification_service import notify
from app.services.swap_service import SwapRejected, apply_swap, check_swap, describe, scope_text

router = APIRouter(prefix="/swap-requests", tags=["Swap Requests"])

NOT_VALID_ANYMORE = "The timetable changed since this was requested, so it is no longer valid."


def _linked_teacher(user: User) -> tuple[uuid.UUID, uuid.UUID]:
    if user.teacher_profile_id is None or user.school_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is not linked to a teacher profile.")
    return user.teacher_profile_id, user.school_id


async def _snapshots(db: AsyncSession, entries: list[TimetableEntry]) -> dict[uuid.UUID, dict]:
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


async def _teacher_user_ids(db: AsyncSession, teacher_id: uuid.UUID) -> list[uuid.UUID]:
    return list((await db.execute(
        select(User.id).where(User.teacher_profile_id == teacher_id, User.is_active.is_(True))
    )).scalars().all())


def _out(req: SwapRequest, requester: str, target: str, me: uuid.UUID) -> SwapRequestOut:
    return SwapRequestOut(
        id=req.id, direction="outgoing" if req.requester_teacher_id == me else "incoming",
        requester_name=requester, target_name=target,
        requester_lesson=req.requester_lesson, target_lesson=req.target_lesson,
        scope=req.scope, effective_date=req.effective_date, message=req.message,
        status=req.status, created_at=req.created_at, responded_at=req.responded_at,
    )


@router.get("/options", response_model=SwapOptions)
async def swap_options(
    current_user: User = Depends(require_role(UserRole.TEACHER)), db: AsyncSession = Depends(get_db)
) -> SwapOptions:
    """My lessons and every colleague's lessons (to pick a swap from)."""
    me, school_id = _linked_teacher(current_user)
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


@router.get("/mine", response_model=list[SwapRequestOut])
async def my_requests(
    current_user: User = Depends(require_role(UserRole.TEACHER)), db: AsyncSession = Depends(get_db)
) -> list[SwapRequestOut]:
    me, _ = _linked_teacher(current_user)
    req_t, tgt_t = aliased(Teacher), aliased(Teacher)
    rows = (
        await db.execute(
            select(SwapRequest, req_t.name, tgt_t.name)
            .join(req_t, req_t.id == SwapRequest.requester_teacher_id)
            .join(tgt_t, tgt_t.id == SwapRequest.target_teacher_id)
            .where(or_(SwapRequest.requester_teacher_id == me, SwapRequest.target_teacher_id == me))
            .order_by(SwapRequest.created_at.desc())
        )
    ).all()
    return [_out(r, a, b, me) for r, a, b in rows]


@router.post("", response_model=SwapRequestOut, status_code=status.HTTP_201_CREATED)
async def create_swap_request(
    body: SwapCreate,
    current_user: User = Depends(require_role(UserRole.TEACHER)),
    db: AsyncSession = Depends(get_db),
) -> SwapRequestOut:
    me, school_id = _linked_teacher(current_user)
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

    snaps = await _snapshots(db, [mine, theirs])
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
        db, await _teacher_user_ids(db, theirs.teacher_id), category="timetable", title="Swap request",
        message=f"{names[me]} asks to swap: you take {describe(snaps[mine.id])}, they take "
                f"{describe(snaps[theirs.id])} ({scope_text(req)})."
                + (f" Note: {req.message}" if req.message else ""),
    )
    await db.commit()
    await db.refresh(req)
    return _out(req, names[me], names[theirs.teacher_id], me)


@router.post("/{request_id}/respond", response_model=SwapRequestOut)
async def respond_to_request(
    request_id: uuid.UUID, body: SwapRespond,
    current_user: User = Depends(require_role(UserRole.TEACHER)),
    db: AsyncSession = Depends(get_db),
) -> SwapRequestOut:
    me, school_id = _linked_teacher(current_user)
    req = (await db.execute(select(SwapRequest).where(
        SwapRequest.id == request_id, SwapRequest.school_id == school_id, SwapRequest.target_teacher_id == me
    ).with_for_update())).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Swap request not found.")
    if req.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request is already {req.status}.")

    names = dict((await db.execute(select(Teacher.id, Teacher.name).where(
        Teacher.id.in_([req.requester_teacher_id, req.target_teacher_id])))).all())
    requester, target = names[req.requester_teacher_id], names[me]
    now = datetime.now(timezone.utc)

    if body.action == "decline":
        req.status, req.responded_at = "declined", now
        notify(db, await _teacher_user_ids(db, req.requester_teacher_id), category="timetable",
               title="Swap declined", message=f"{target} declined your swap request ({describe(req.requester_lesson)}).")
        await db.commit()
        await db.refresh(req)
        return _out(req, requester, target, me)

    # ---- accept: lock both lessons, re-validate against the timetable as it is now
    entries = {e.id: e for e in (await db.execute(
        select(TimetableEntry).where(TimetableEntry.id.in_([i for i in (req.requester_entry_id, req.target_entry_id) if i]))
        .order_by(TimetableEntry.id).with_for_update()
    )).scalars()}
    a, b = entries.get(req.requester_entry_id), entries.get(req.target_entry_id)
    try:
        if a is None or b is None or a.teacher_id != req.requester_teacher_id or b.teacher_id != req.target_teacher_id:
            raise SwapRejected(NOT_VALID_ANYMORE, expire=True)
        date_a, date_b = await check_swap(db, school_id, a, b, req.scope, req.effective_date)
    except SwapRejected as e:
        if e.expire:
            req.status, req.responded_at = "expired", now
            await db.commit()
        raise HTTPException(e.status_code, str(e)) from e

    apply_swap(db, school_id, req, a, b, date_a, date_b)
    req.status, req.responded_at = "accepted", now
    notify(db, await _teacher_user_ids(db, req.requester_teacher_id), category="timetable",
           title="Swap accepted", message=f"{target} accepted your swap ({scope_text(req)}). The timetable is updated.")
    principals = (await db.execute(select(User.id).where(
        User.school_id == school_id, User.role == UserRole.PRINCIPAL, User.is_active.is_(True)))).scalars().all()
    notify(db, principals, category="timetable", title="Teachers swapped lessons",
           message=f"{requester} and {target} swapped {describe(req.requester_lesson)} with "
                   f"{describe(req.target_lesson)} ({scope_text(req)}).")
    try:
        await db.commit()
    except IntegrityError as e:  # someone else swapped one of these lessons on that date
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "One of these lessons was just swapped by someone else.") from e
    await db.refresh(req)
    return _out(req, requester, target, me)


@router.post("/{request_id}/cancel", response_model=SwapRequestOut)
async def cancel_request(
    request_id: uuid.UUID,
    current_user: User = Depends(require_role(UserRole.TEACHER)),
    db: AsyncSession = Depends(get_db),
) -> SwapRequestOut:
    me, school_id = _linked_teacher(current_user)
    req = (await db.execute(select(SwapRequest).where(
        SwapRequest.id == request_id, SwapRequest.school_id == school_id, SwapRequest.requester_teacher_id == me
    ).with_for_update())).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Swap request not found.")
    if req.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only pending requests can be cancelled (this one is {req.status}).")
    req.status, req.responded_at = "cancelled", datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(req)
    names = dict((await db.execute(select(Teacher.id, Teacher.name).where(
        Teacher.id.in_([req.requester_teacher_id, req.target_teacher_id])))).all())
    return _out(req, names[req.requester_teacher_id], names[req.target_teacher_id], me)
