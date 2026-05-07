"""Auth schemas (signup / login / duplicate check)."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from models.user import UserRole, UserStatus
from schemas.department import DepartmentBriefResponse


# ---------- 공용 검증 ----------
def _strip_or_raise(v: str) -> str:
    """빈 문자열/공백 금지 + 양쪽 공백 strip."""
    if v is None or not v.strip():
        raise ValueError("must not be empty")
    return v.strip()


# ---------- 중복 체크 응답 ----------
class LoginIdCheckResponse(BaseModel):
    login_id: EmailStr
    available: bool


# ---------- Signup ----------
class SignupRequest(BaseModel):
    """회원가입 요청.

    프론트 폼의 매핑:
      - 성함        -> name
      - 사내 이메일 -> login_id (소문자로 정규화)
      - 부서        -> department_id (UUID)
      - 비밀번호    -> password (8~128자, argon2id)
      - 약관 동의   -> terms_agreed (필수, false면 422)

    role 은 회원가입에서 받지 않는다 (항상 ENGINEER 로 생성).
    사번은 사용하지 않는다 — 사용자 식별은 login_id(이메일) 로만.

    extra="forbid" 로 알려지지 않은 필드(예: role, status) 가 들어오면
    422 로 거부 — mass-assignment / 권한 상승 시도 차단.
    """
    model_config = ConfigDict(extra="forbid")

    login_id: EmailStr
    # 비밀번호: argon2id 사용. 길이 상한은 DoS 방어용 (해싱 비용 폭주 방지)
    password: str = Field(..., min_length=8, max_length=128)
    name: str = Field(..., min_length=1, max_length=100)
    department_id: uuid.UUID
    terms_agreed: bool = Field(..., description="이용약관 + 개인정보 수집·이용 동의 (필수)")

    @field_validator("login_id")
    @classmethod
    def _login_id_lower(cls, v: EmailStr) -> EmailStr:
        return v.lower()

    @field_validator("name")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        return _strip_or_raise(v)

    @field_validator("password")
    @classmethod
    def _password_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v

    @field_validator("terms_agreed")
    @classmethod
    def _terms_must_be_true(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("terms must be agreed to sign up")
        return v


class SignupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: EmailStr
    name: str | None = None
    role: UserRole
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    terms_agreed_at: datetime | None = None
    created_at: datetime


# ---------- Login ----------
class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login_id: EmailStr
    password: str

    @field_validator("login_id")
    @classmethod
    def _login_id_lower(cls, v: EmailStr) -> EmailStr:
        return v.lower()

    @field_validator("password")
    @classmethod
    def _password_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v


class LoginResponse(BaseModel):
    """Login 응답 스키마 (참고용). 라우터는 dict 로 직접 조립해서 반환한다."""
    user_id: uuid.UUID
    login_id: EmailStr
    name: str | None = None
    role: UserRole
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    must_change_password: bool = False
    access_token: str
    token_type: str = "bearer"
