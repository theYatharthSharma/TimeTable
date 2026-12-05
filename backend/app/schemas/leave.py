import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

LeaveType = Literal["casual", "sick", "personal", "other"]
LeaveStatus = Literal["pending", "approved", "rejected", "cancelled"]
MAX_LEAVE_DAYS = 90


class LeaveRequestCreate(BaseModel):
    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 5:
            raise ValueError("Reason must be at least 5 characters.")
        return v

    @model_validator(mode="after")
    def check_dates(self) -> "LeaveRequestCreate":
        if self.end_date < self.start_date:
            raise ValueError("End date cannot be before start date.")
        if (self.end_date - self.start_date).days >= MAX_LEAVE_DAYS:
            raise ValueError(f"A single request can cover at most {MAX_LEAVE_DAYS} days.")
        return self


class LeaveDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class LeaveRequestOut(BaseModel):
    id: uuid.UUID
    teacher_id: uuid.UUID
    teacher_name: str
    leave_type: str
    start_date: date
    end_date: date
    reason: str
    status: str
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime
