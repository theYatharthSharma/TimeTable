import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field, model_validator

SwapScope = Literal["day", "week", "permanent"]


class SwapCreate(BaseModel):
    my_entry_id: uuid.UUID
    target_entry_id: uuid.UUID
    scope: SwapScope
    date: dt.date | None = None  # required for day / week
    message: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def need_date(self) -> "SwapCreate":
        if self.scope in ("day", "week") and self.date is None:
            raise ValueError("Choose the date for this swap.")
        if self.scope == "permanent":
            self.date = None
        return self


class SwapRespond(BaseModel):
    action: Literal["accept", "decline"]


class LessonSnapshot(BaseModel):
    day: str
    period: int
    section_label: str
    subject_name: str


class LessonOption(LessonSnapshot):
    entry_id: uuid.UUID


class ColleagueOption(BaseModel):
    id: uuid.UUID
    name: str
    lessons: list[LessonOption]


class SwapOptions(BaseModel):
    my_lessons: list[LessonOption]
    colleagues: list[ColleagueOption]


class SwapRequestOut(BaseModel):
    id: uuid.UUID
    direction: Literal["outgoing", "incoming"]
    requester_name: str
    target_name: str
    requester_lesson: LessonSnapshot
    target_lesson: LessonSnapshot
    scope: SwapScope
    effective_date: dt.date | None
    message: str | None
    status: str
    created_at: dt.datetime
    responded_at: dt.datetime | None
