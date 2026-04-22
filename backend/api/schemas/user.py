"""User schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.user import UserRole, UserStatus


# ---------- GET /users/me ----------
class MeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str | None
    role: UserRole
    employee_id: str | None
    status: UserStatus
    created_at: datetime
    updated_at: datetime


# ---------- PATCH /users/me ----------
class UserUpdateRequest(BaseModel):
    """명세: password만 수정 가능. login_id/role/employee_id/status는 불가."""
    password: str | None = None

    @field_validator("password")
    @classmethod
    def _not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v


class UserUpdateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str | None
    role: UserRole
    employee_id: str | None
    updated_at: datetime


# ---------- Admin용 상세 ----------
class AdminUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str | None
    role: UserRole
    employee_id: str | None
    status: UserStatus
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    rejected_by: uuid.UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class RejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
