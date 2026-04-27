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


class EmployeeIdCheckResponse(BaseModel):
    employee_id: str
    available: bool


# ---------- Signup ----------
class SignupRequest(BaseModel):
    """회원가입 요청.

    프론트 폼의 매핑:
      - 성함        -> name
      - 사내 이메일 -> login_id (소문자로 정규화)
      - 부서        -> department_id (UUID)
      - 비밀번호    -> password (8~128자, argon2id)
      - 사번        -> employee_id ('EMP-' 로 시작)
      - 약관 동의   -> terms_agreed (필수, false면 422)

    role 은 일반 회원가입에서는 받지 않는다 (항상 ENGINEER로 생성).
    admin 계정은 시드 또는 admin 라우터의 사용자 수정 API로만 발급.
    """
    login_id: EmailStr
    # 비밀번호: argon2id 사용. 길이 상한은 DoS 방어용 (해싱 비용 폭주 방지)
    password: str = Field(..., min_length=8, max_length=128)
    name: str = Field(..., min_length=1, max_length=100)
    employee_id: str = Field(..., min_length=1, max_length=100)
    department_id: uuid.UUID
    terms_agreed: bool = Field(..., description="이용약관 + 개인정보 수집·이용 동의 (필수)")

    @field_validator("login_id")
    @classmethod
    def _login_id_lower(cls, v: EmailStr) -> EmailStr:
        # EmailStr 는 단순 str 호환. lower() 적용.
        return v.lower()

    @field_validator("name", "employee_id")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        return _strip_or_raise(v)

    @field_validator("password")
    @classmethod
    def _password_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v

    @field_validator("employee_id")
    @classmethod
    def _employee_id_prefix(cls, v: str) -> str:
        # 명세상 사번은 "EMP-" 로 시작. 그 이후 형식은 운영팀 자율.
        if not v.startswith("EMP-"):
            raise ValueError("employee_id must start with 'EMP-'")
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
    employee_id: str
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    terms_agreed_at: datetime | None = None
    created_at: datetime


# ---------- Login ----------
class LoginRequest(BaseModel):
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
    employee_id: str
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    access_token: str
    token_type: str = "bearer"
