import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.input_validation import validate_letters_only


class SubjectCreate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return validate_letters_only(value)

    name: str
    code: str
    weekly_periods: int = 1
    standard_ids: list[uuid.UUID] = Field(default_factory=list)


class SubjectUpdate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_letters_only(value)

    name: str | None = None
    code: str | None = None
    weekly_periods: int | None = None
    standard_ids: list[uuid.UUID] | None = None


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    weekly_periods: int
    color_bg: str
    color_text: str
    color_border: str
    standard_ids: list[uuid.UUID] = Field(default_factory=list)
