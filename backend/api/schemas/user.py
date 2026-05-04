"""User schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.user import UserRole, UserStatus
from schemas.department import DepartmentBriefResponse


# ---------- GET /users/me ----------
class MeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str | None
    name: str | None = None
    role: UserRole
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    terms_agreed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# ---------- PATCH /users/me ----------
class UserUpdateRequest(BaseModel):
    """명세: password만 수정 가능. login_id/role/status 는 불가."""
    model_config = ConfigDict(extra="forbid")

    # 비밀번호: argon2id 사용. 길이 상한은 DoS 방어용
    password: str | None = Field(default=None, min_length=8, max_length=128)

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
    name: str | None = None
    role: UserRole
    updated_at: datetime


# ---------- Admin용 상세 ----------
class AdminUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str | None
    name: str | None = None
    role: UserRole
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    terms_agreed_at: datetime | None = None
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


# ---------- DELETE /admin/users ----------
class AdminUserDeleteRequest(BaseModel):
    """admin 이 특정 사용자를 삭제. 대상 user_id 를 body 로 전달."""
    user_id: uuid.UUID


# ---------- PATCH /admin/users/{id} ----------
class AdminUserUpdateRequest(BaseModel):
    """admin 이 사용자 정보를 수정 (이름/부서/역할).

    모든 필드 옵션. password 는 admin 도 변경 불가 (사용자 본인이 /users/me 에서만).
    """
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    department_id: uuid.UUID | None = None
    role: UserRole | None = None

    @field_validator("name")
    @classmethod
    def _name_strip(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not v.strip():
            raise ValueError("must not be empty")
        return v.strip()
