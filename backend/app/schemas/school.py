import uuid

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.input_validation import validate_school_name


class SchoolCreate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return validate_school_name(value)

    name: str
    academic_year: str = "2026-27"
    working_days: list[str] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    periods_per_day: int = 6
    period_duration_min: int = 45
    start_time: str = "08:00"


class SchoolUpdate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_school_name(value)

    name: str | None = None
    academic_year: str | None = None
    working_days: list[str] | None = None
    periods_per_day: int | None = None
    period_duration_min: int | None = None
    start_time: str | None = None


class SchoolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    academic_year: str
    working_days: list[str]
    periods_per_day: int
    period_duration_min: int
    start_time: str
