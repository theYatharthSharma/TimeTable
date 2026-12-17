"""Plain-code helpers that turn the words the model heard into real dates, days, people and lessons.

The model never does date arithmetic or looks anything up; everything here is deterministic.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

from app.core.config import settings
from app.models.timetable import DayOfWeek
from app.schemas.swap import ColleagueOption, LessonOption

_MONTH_WORD = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b")
_NUMERIC_DATE = re.compile(r"\d{1,2}\s*[/\-.]\s*\d{1,2}")
_HAS_YEAR = re.compile(r"\b\d{4}\b|\d{1,2}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*\d{2,4}")
_ORDINAL = re.compile(r"(\d+)(st|nd|rd|th)\b")
_HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "sir", "madam", "mam", "maam", "prof", "professor"}


def school_today(now: datetime | None = None) -> date:
    """Today's date in the school's timezone (the server clock may be UTC, a day behind India)."""
    zone = ZoneInfo(settings.SCHOOL_TIMEZONE)
    return (now.astimezone(zone) if now else datetime.now(zone)).date()


def resolve_day(text: str) -> DayOfWeek | None:
    word = text.strip().lower()
    if len(word) < 3:
        return None
    for day in DayOfWeek:
        if day.value.lower().startswith(word):
            return day
    return None


def resolve_date(text: str, today: date) -> date | None:
    """'tomorrow', 'next monday', '16th Dec', '16/12/2026' -> a date, or None if unclear."""
    t = " ".join(text.lower().split())
    if not t:
        return None
    if t == "today":
        return today
    if t == "tomorrow":
        return today + timedelta(days=1)
    if t == "day after tomorrow":
        return today + timedelta(days=2)

    weekday = resolve_day(re.sub(r"^(next|this)\s+", "", t))
    if weekday is not None:
        order = list(DayOfWeek).index(weekday)  # Monday=0 matches date.weekday()
        ahead = (order - today.weekday()) % 7 or 7  # strictly after today
        return today + timedelta(days=ahead)

    if not (_MONTH_WORD.search(t) or _NUMERIC_DATE.search(t)):
        return None  # e.g. "16", "soon", "someday next week"
    cleaned = _ORDINAL.sub(r"\1", t).replace(" of ", " ")
    if _HAS_YEAR.search(cleaned):
        try:
            return date_parser.parse(cleaned, dayfirst=True).date()
        except (ValueError, OverflowError):
            return None
    # No year said: the first upcoming occurrence (a leap day may need a few years).
    for offset in range(5):
        try:
            candidate = date_parser.parse(cleaned, dayfirst=True, default=datetime(today.year + offset, 1, 1)).date()
        except (ValueError, OverflowError):
            continue
        if candidate >= today:
            return candidate
    return None


@dataclass
class ColleagueMatch:
    status: Literal["one", "none", "many"]
    matches: list[ColleagueOption] = field(default_factory=list)


def _name_tokens(name: str) -> list[str]:
    words = re.sub(r"[^a-z\s]", " ", name.lower()).split()
    return [w for w in words if w not in _HONORIFICS]


def resolve_colleague(name: str, colleagues: list[ColleagueOption]) -> ColleagueMatch:
    said = _name_tokens(name)
    if not said:
        return ColleagueMatch("none")
    exact = [c for c in colleagues if _name_tokens(c.name) == said]
    if len(exact) == 1:
        return ColleagueMatch("one", exact)
    matches = [c for c in colleagues if set(said) <= set(_name_tokens(c.name))]
    if not matches:
        return ColleagueMatch("none")
    return ColleagueMatch("one" if len(matches) == 1 else "many", matches)


def find_lesson(lessons: list[LessonOption], day: DayOfWeek | None, period: int | None) -> LessonOption | None:
    if day is None or period is None:
        return None
    return next((l for l in lessons if l.day == day.value and l.period == period), None)
