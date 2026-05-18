"""DrawingAccessGrant 스키마."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.drawing_access_grant import DrawingGrantScope, DrawingGrantStatus


# ---------- 요청 ----------
class GrantCreateRequest(BaseModel):
    """도면 공유 요청 생성. owner 만 호출 (admin 은 도면 영역에서 손 뗌).

    grantee_user_id 는 owner 부서 정책의 share_mode 에 따라 의미가 다름:
      - INDIVIDUAL : 필수. 지정된 사용자 1명에게 grant 생성.
      - TEAM       : 무시됨. owner 부서 ACTIVE 멤버 전원에게 일괄 grant.

    expires_at 과 duration_days 는 둘 중 하나만 사용.
    둘 다 없으면 부서 정책의 default_grant_duration_days 적용,
    그것도 없으면 영구(부서 정책이 영구를 허용할 때만).
    """
    model_config = ConfigDict(extra="forbid")

    grantee_user_id: uuid.UUID | None = Field(
        default=None,
        description="공유 받을 사람 user_id (INDIVIDUAL 모드 필수, TEAM 모드 무시)",
    )
    grantee_user_name: str | None = Field(
        default=None,
        description="공유 받을 사람 이름 (표시용, 서버는 DB의 user.name 을 신뢰 소스로 사용)",
    )
    requested_by: uuid.UUID | None = Field(
        default=None,
        description="공유 요청한 사람 user_id (표시용, 서버는 JWT 의 current_user 를 신뢰 소스로 사용)",
    )
    requested_by_name: str | None = Field(
        default=None,
        description="공유 요청한 사람 이름 (표시용, 서버는 DB의 user.name 을 신뢰 소스로 사용)",
    )
    expires_at: datetime | None = None
    duration_days: int | None = Field(default=None, ge=1, le=36500)

    @field_validator("duration_days")
    @classmethod
    def _both_not_set(cls, v: int | None, info) -> int | None:
        if v is not None and info.data.get("expires_at") is not None:
            raise ValueError("Specify either expires_at or duration_days, not both")
        return v


class GrantRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


# ---------- 응답 ----------
class GrantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_id: uuid.UUID
    drawing_no: str | None = None
    drawing_original_filename: str | None = None
    grantee_user_id: uuid.UUID
    grantee_user_name: str | None = None
    grantee_user_email: str | None = None
    grantee_department_name: str | None = None
    requested_by: uuid.UUID | None
    requested_by_name: str | None = None
    approver_user_id: uuid.UUID | None
    status: DrawingGrantStatus
    scope: DrawingGrantScope
    lca_department_id: uuid.UUID | None
    expires_at: datetime | None
    approved_at: datetime | None
    rejected_at: datetime | None
    revoked_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime


class GrantListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_id: uuid.UUID
    drawing_no: str | None = None
    drawing_original_filename: str | None = None
    grantee_user_id: uuid.UUID
    grantee_user_name: str | None = None
    grantee_user_email: str | None = None
    grantee_department_name: str | None = None
    requested_by: uuid.UUID | None = None
    requested_by_name: str | None = None
    status: DrawingGrantStatus
    scope: DrawingGrantScope
    expires_at: datetime | None
    created_at: datetime
