"""DepartmentPolicy 스키마."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from models.department_policy import DrawingShareMode


class DepartmentPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: uuid.UUID
    share_mode: DrawingShareMode
    auto_approve_intra_team: bool
    auto_approve_cross_team: bool
    allow_manager_share_without_owner_consent: bool
    allow_re_request_after_reject: bool
    re_request_cooldown_hours: int
    max_grant_duration_days: int | None
    default_grant_duration_days: int | None
    updated_by: uuid.UUID | None
    updated_at: datetime


class DepartmentPolicyUpdateRequest(BaseModel):
    """모든 필드 옵션. 주어진 값만 갱신.

    NULL 명시는 sentinel 로 구분이 안 되므로 *_days 의 명시적 unset 은
    별도 엔드포인트(예: DELETE) 또는 음수 값으로 표현하지 않는다.
    필요 시 max_grant_duration_days=999999 같은 큰 값으로 사실상 영구 허용.
    """
    model_config = ConfigDict(extra="forbid")

    share_mode: DrawingShareMode | None = None
    auto_approve_intra_team: bool | None = None
    auto_approve_cross_team: bool | None = None
    allow_manager_share_without_owner_consent: bool | None = None
    allow_re_request_after_reject: bool | None = None
    re_request_cooldown_hours: int | None = Field(default=None, ge=0, le=24 * 365)
    max_grant_duration_days: int | None = Field(default=None, ge=1, le=36500)
    default_grant_duration_days: int | None = Field(default=None, ge=1, le=36500)
