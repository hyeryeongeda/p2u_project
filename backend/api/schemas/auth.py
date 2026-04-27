"""Auth schemas (signup / login / duplicate check)."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from models.user import UserRole, UserStatus


def _non_blank(v: str) -> str:
    """빈 문자열 및 공백만 있는 값 금지."""
    if not v or not v.strip():
        raise ValueError("must not be empty")
    return v


# ---------- 중복 체크 응답 ----------
class LoginIdCheckResponse(BaseModel):
    login_id: EmailStr
    available: bool


class EmployeeIdCheckResponse(BaseModel):
    employee_id: str
    available: bool


# ---------- Signup ----------
class SignupRequest(BaseModel):
    """회원가입 요청. login_id는 이메일 형식, password/employee_id는 빈 값만 금지."""
    login_id: EmailStr
    password: str
    role: UserRole
    employee_id: str

    @field_validator("password", "employee_id")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        return _non_blank(v)


class SignupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: EmailStr
    role: UserRole
    employee_id: str
    status: UserStatus
    created_at: datetime


# ---------- Login ----------
class LoginRequest(BaseModel):
    login_id: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        return _non_blank(v)


class LoginResponse(BaseModel):
    """Login 응답. user_id 필드는 라우터에서 dict로 조립해서 반환."""
    user_id: uuid.UUID
    login_id: EmailStr
    role: UserRole
    employee_id: str
    status: UserStatus
    access_token: str
    token_type: str = "bearer"
