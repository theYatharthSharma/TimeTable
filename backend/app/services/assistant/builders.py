"""Turn what the model heard (a draft dict) into either a confirm card, a follow-up question,
or a plain reply. No model calls and no writes happen here; everything is checked against real data.

Draft keys use the names in ParsedRequest, plus ids set by button choices
(leave_type, colleague_id, my_entry_id, target_entry_id, swap_scope).
A proposal's `payload` is directly executable (LeaveRequestCreate / SwapCreate / notice fields).
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserRole
from app.schemas.assistant import Choice, SummaryRow
from app.schemas.leave import LeaveRequestCreate
from app.schemas.notice import NOTICE_BODY_MAX
from app.schemas.swap import LessonOption, SwapCreate
from app.services.assistant.resolver import find_lesson, resolve_colleague, resolve_date, resolve_day
from app.services.swap_actions import get_swap_options

LEAVE_TYPES = ("casual", "sick", "personal", "other")
SWAP_SCOPES = (("day", "Just one day"), ("week", "One week"), ("permanent", "Permanently"))
MAX_LESSON_CHOICES = 12


@dataclass
class BuildResult:
    kind: Literal["proposal", "needs_input", "reply"]
    text: str
    payload: dict = field(default_factory=dict)
    rows: list[SummaryRow] = field(default_factory=list)
    choices: list[Choice] = field(default_factory=list)


def _reply(text: str) -> BuildResult:
    return BuildResult("reply", text)


def _ask(text: str, draft: dict, choices: list[Choice] | None = None) -> BuildResult:
    return BuildResult("needs_input", text, payload=draft, choices=choices or [])


def _proposal(text: str, payload: dict, rows: list[tuple[str, str]]) -> BuildResult:
    return BuildResult("proposal", text, payload=payload, rows=[SummaryRow(label=a, value=b) for a, b in rows])


def fmt_date(d: date) -> str:
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b %Y')}"


def _lesson_label(l: LessonOption) -> str:
    return f"{l.day[:3]} P{l.period}: {l.section_label}, {l.subject_name}"


def _ask_lesson(text: str, draft: dict, field_name: str, lessons: list[LessonOption]) -> BuildResult:
    if 0 < len(lessons) <= MAX_LESSON_CHOICES:
        choices = [Choice(field=field_name, value=str(l.entry_id), label=_lesson_label(l)) for l in lessons]
        return _ask(text, draft, choices)
    return _ask(f"{text} Tell me the day and period, for example 'Monday period 3'.", draft)


def _first_error(exc: ValidationError) -> str:
    return exc.errors()[0]["msg"].removeprefix("Value error, ")


# --------------------------------------------------------------------------- leave
async def build_leave(db: AsyncSession | None, user: User | None, draft: dict, today: date) -> BuildResult:
    d = dict(draft)
    if d.get("on_behalf_of"):
        return _reply("I can only apply leave for you, not for someone else.")

    start_text = d.get("start_date_text")
    if not start_text:
        return _ask("Which date do you want leave from?", d)
    start = resolve_date(start_text, today)
    if start is None:
        d.pop("start_date_text")
        return _ask(f"I couldn't understand the date '{start_text}'. Please tell me the date, for example 16 Dec 2026.", d)

    end = start
    end_text = d.get("end_date_text")
    if end_text:
        parsed_end = resolve_date(end_text, today)
        if parsed_end is None or parsed_end < start:
            d.pop("end_date_text")
            return _ask(f"I couldn't use '{end_text}' as the last day of leave. Please tell me the last day, for example 18 Dec 2026.", d)
        end = parsed_end
    if end < today:
        return _reply(f"{fmt_date(end)} is in the past, so I can't apply leave for it.")

    leave_type = d.get("leave_type")
    if leave_type not in LEAVE_TYPES:
        return _ask("What type of leave is this?", d, [Choice(field="leave_type", value=t, label=t.capitalize()) for t in LEAVE_TYPES])

    reason = (d.get("reason") or "").strip()
    if len(reason) < 5:
        reason = f"{leave_type.capitalize()} leave"
    payload = {"leave_type": leave_type, "start_date": start.isoformat(), "end_date": end.isoformat(), "reason": reason}
    try:
        LeaveRequestCreate(**payload)
    except ValidationError as exc:
        return _reply(f"I can't submit that: {_first_error(exc)}")

    days = (end - start).days + 1
    span = fmt_date(start) if days == 1 else f"{fmt_date(start)} to {fmt_date(end)}"
    return _proposal("I'll submit this leave request:", payload, [
        ("Dates", f"{span} ({days} day{'s' if days != 1 else ''})"),
        ("Type", leave_type.capitalize()),
        ("Reason", reason),
    ])


# --------------------------------------------------------------------------- swap
async def build_swap(db: AsyncSession, user: User, draft: dict, today: date) -> BuildResult:
    d = dict(draft)
    if d.get("on_behalf_of"):
        return _reply("I can only request swaps for you, not for someone else.")
    options = await get_swap_options(db, user)

    # 1. who
    colleague = next((c for c in options.colleagues if str(c.id) == d.get("colleague_id")), None)
    if colleague is None:
        d.pop("colleague_id", None)
        name = d.get("colleague_name")
        if not name:
            return _ask("Who would you like to swap with?", d)
        match = resolve_colleague(name, options.colleagues)
        if match.status == "none":
            return _reply(f"I couldn't find a colleague named {name} with lessons to swap.")
        if match.status == "many":
            d.pop("colleague_name")
            return _ask("Which colleague do you mean?", d, [Choice(field="colleague_id", value=str(c.id), label=c.name) for c in match.matches])
        colleague = match.matches[0]
    d["colleague_id"] = str(colleague.id)
    d.pop("colleague_name", None)

    # 2. my lesson
    if not options.my_lessons:
        return _reply("I can't find any lessons for you in the timetable yet.")
    mine = next((l for l in options.my_lessons if str(l.entry_id) == d.get("my_entry_id")), None)
    if mine is None:
        d.pop("my_entry_id", None)
        mine, d = _pick_lesson(options.my_lessons, d, "my_day", "my_period")
        if mine is None:
            return _lesson_question("your", d, "my_entry_id", options.my_lessons, "my_day", "my_period")
    # 3. their lesson
    theirs = next((l for l in colleague.lessons if str(l.entry_id) == d.get("target_entry_id")), None)
    if theirs is None:
        d.pop("target_entry_id", None)
        theirs, d = _pick_lesson(colleague.lessons, d, "their_day", "their_period")
        if theirs is None:
            return _lesson_question(f"{colleague.name}'s", d, "target_entry_id", colleague.lessons, "their_day", "their_period")

    # 4. how long
    scope = d.get("swap_scope")
    if scope not in {s for s, _ in SWAP_SCOPES}:
        return _ask("How long should this swap last?", d, [Choice(field="swap_scope", value=s, label=label) for s, label in SWAP_SCOPES])

    # 5. which date (day / week only)
    effective = None
    if scope != "permanent":
        text = d.get("swap_date_text")
        effective = resolve_date(text, today) if text else None
        if effective is None or effective < today:
            d.pop("swap_date_text", None)
            hint = "Which date is this for?" if scope == "day" else "Which week? Give any date in that week."
            return _ask(f"{hint} For example 16 Dec 2026.", d)

    payload = {"my_entry_id": str(mine.entry_id), "target_entry_id": str(theirs.entry_id), "scope": scope,
               "date": effective.isoformat() if effective else None}
    try:
        SwapCreate(**payload)
    except ValidationError as exc:
        return _reply(f"I can't send that: {_first_error(exc)}")
    when = {
        "permanent": "Permanently",
        "day": f"Only on {fmt_date(effective)}" if effective else "",
        "week": f"The week of {fmt_date(effective - timedelta(days=effective.weekday()))}" if effective else "",
    }[scope]
    return _proposal("I'll send this swap request. They will need to accept it:", payload, [
        ("Your lesson", _lesson_label(mine)),
        ("Swap with", colleague.name),
        ("Their lesson", _lesson_label(theirs)),
        ("When", when),
    ])


def _pick_lesson(lessons: list[LessonOption], d: dict, day_key: str, period_key: str):
    day = resolve_day(d[day_key]) if d.get(day_key) else None
    return find_lesson(lessons, day, d.get(period_key)), d


def _lesson_question(whose: str, d: dict, field_name: str, lessons: list[LessonOption], day_key: str, period_key: str) -> BuildResult:
    said_day, said_period = d.pop(day_key, None), d.pop(period_key, None)
    if said_day and said_period:
        text = f"{whose.capitalize()} timetable has no lesson on {said_day} period {said_period}. Which one do you mean?"
    else:
        text = f"Which of {whose} lessons do you mean?"
        day = resolve_day(said_day) if said_day else None
        narrowed = [l for l in lessons if day and l.day == day.value]
        lessons = narrowed or lessons
    return _ask_lesson(text, d, field_name, lessons)


# --------------------------------------------------------------------------- notice
async def build_notice(db: AsyncSession, user: User, draft: dict, today: date) -> BuildResult:
    d = dict(draft)
    body = (d.get("notice_body") or "").strip()
    if not body:
        d.pop("notice_body", None)
        return _ask("What should the notice say?", d)
    if len(body) > NOTICE_BODY_MAX:
        return _reply(f"That notice is {len(body)} characters long. Notices can be up to {NOTICE_BODY_MAX} characters.")
    count = (
        await db.execute(
            select(func.count()).select_from(User).where(
                User.school_id == user.school_id, User.role == UserRole.TEACHER, User.is_active.is_(True)
            )
        )
    ).scalar_one()
    if count == 0:
        return _reply("There are no active teachers at your school to send this to.")
    title = (d.get("notice_title") or "").strip()[:160] or "Notice"
    return _proposal("I'll publish this notice:", {"title": title, "body": body}, [
        ("Title", title), ("Message", body), ("To", f"All teachers at your school ({count})"),
    ])
