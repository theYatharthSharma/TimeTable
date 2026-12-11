import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.models.user import UserRole


# One password rule for every account-creation and password-change path.
Password = Annotated[str, Field(min_length=8, max_length=72)]


class UserBase(BaseModel):
    full_name: str
    email: EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class PrincipalCreate(UserBase):
    """Admin creates a principal for a specific school."""
    password: Password
    school_id: uuid.UUID


class TeacherAccountCreate(UserBase):
    """Principal creates a teacher LOGIN linked to an existing Teacher profile."""
    password: Password
    teacher_profile_id: uuid.UUID


class ProfileUpdate(BaseModel):
    """Self-service profile edit. Email, role and school are deliberately not editable here."""
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: Password


class UserOut(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: UserRole
    is_active: bool
    school_id: uuid.UUID | None = None
    teacher_profile_id: uuid.UUID | None = None
