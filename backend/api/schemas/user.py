"""User schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.user import UserRole, UserStatus
from schemas.department import DepartmentBriefResponse


# ---------- GET /users/me ----------
class MeResponse(BaseModel):
    """본인 정보. managed_departments 는 매니저로 등록된 부서 목록 (없으면 빈 배열).

    프론트가 매니저 대시보드/홈에서 "내가 부서장인 부서" 표시할 때 활용.
    role==MANAGER 라도 직접 등록되지 않았으면 빈 배열일 수 있음 (관리 부서 없음).
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str | None
    name: str | None = None
    role: UserRole
    status: UserStatus
    department: DepartmentBriefResponse | None = None
    managed_departments: list[DepartmentBriefResponse] = Field(default_factory=list)
    must_change_password: bool = False
    terms_agreed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# ---------- PATCH /users/me/password ----------
class PasswordChangeRequest(BaseModel):
    """본인 비밀번호 변경.

    보안: current_password 를 함께 받아 서버에서 verify 한 후에만
    new_password 로 교체한다. 세션 탈취 시 비밀번호 조용히 갈아치우는
    공격을 막기 위한 것.
    """
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=128)
    # 새 비밀번호: argon2id 해싱. 길이 상한은 DoS 방어용.
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("current_password", "new_password")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v


class PasswordChangeResponse(BaseModel):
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
    must_change_password: bool = False
    terms_agreed_at: datetime | None = None
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    rejected_by: uuid.UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# ---------- POST /admin/users/{id}/password-reset ----------
class AdminPasswordResetResponse(BaseModel):
    """admin 임시 비밀번호 발급 응답.

    temp_password 평문은 이 응답에서 단 한 번만 노출되며 이후 어디에도 저장
    되지 않는다. admin 이 사용자에게 사내 채널로 전달하고, 사용자는 이 비번
    으로 expires_at 이전에 로그인 → /users/me/password 에서 즉시 변경한다.
    만료 후 로그인 시도는 401 TEMP_PASSWORD_EXPIRED.
    """
    user_id: uuid.UUID
    login_id: str | None
    temp_password: str
    must_change_password: bool
    expires_at: datetime


class RejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


# ---------- GET /users/search ----------
class UserSearchItem(BaseModel):
    """도면 공유 자동완성용 최소 프로필.

    이메일(login_id) 노출 정책 — 하이브리드:
      - caller 와 같은 본부(조직 트리 같은 root 의 자손) → 평문
      - 그 외 → 마스킹 ("k********@ssafy.com")
      - admin caller → 항상 평문
    login_id_masked 는 마스킹 여부 플래그. 프론트는 이 값으로 UI(예: 회색 처리,
    "외부 본부" 배지)를 차등 표시할 수 있다.

    login_id/name 이 non-null 인 이유: 두 컬럼은 scrubbed soft delete 시
    NULL 처리되지만(=status DELETED), 검색은 status==ACTIVE 만 통과시키므로
    응답에서는 항상 값이 존재한다. 프론트는 None 처리 분기 불필요.
    department 는 가입 후 admin 이 부서를 SET NULL 한 케이스가 있을 수 있어 nullable.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_id: str
    login_id_masked: bool = False
    name: str
    role: UserRole | None = None
    department: DepartmentBriefResponse | None = None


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
