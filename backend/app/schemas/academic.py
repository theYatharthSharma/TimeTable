import uuid

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.input_validation import validate_alphanumeric


class StandardCreate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_alphanumeric(value)

    level: int
    name: str | None = None


class StandardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    level: int
    name: str


class SectionCreate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = validate_alphanumeric(value)
        if len(value) > 2:
            raise ValueError("Section name cannot exceed 2 characters.")
        return value

    standard_id: uuid.UUID
    name: str
    room_number: str | None = None


class SectionUpdate(BaseModel):
    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = validate_alphanumeric(value)
        if len(value) > 2:
            raise ValueError("Section name cannot exceed 2 characters.")
        return value

    name: str | None = None
    room_number: str | None = None
    assigned_subject_ids: list[uuid.UUID] | None = None
    assigned_teacher_ids: list[uuid.UUID] | None = None


class SectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    standard_id: uuid.UUID
    name: str
    room_number: str | None
