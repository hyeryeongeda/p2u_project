"""Department 스키마."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _non_blank(v: str) -> str:
    if not v or not v.strip():
        raise ValueError("must not be empty")
    return v.strip()


# ---------- 응답 ----------
class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str | None = None
    parent_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class DepartmentBriefResponse(BaseModel):
    """User 응답에 임베드되는 축약 부서 정보."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str | None = None


class DepartmentTreeNode(BaseModel):
    """재귀 트리 응답."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str | None = None
    parent_id: uuid.UUID | None = None
    children: list["DepartmentTreeNode"] = Field(default_factory=list)


DepartmentTreeNode.model_rebuild()


class DepartmentManagerResponse(BaseModel):
    """부서 매니저 항목."""
    model_config = ConfigDict(from_attributes=True)

    department_id: uuid.UUID
    user_id: uuid.UUID
    assigned_by: uuid.UUID | None = None
    assigned_at: datetime


# ---------- 요청 ----------
class DepartmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=50)
    parent_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        return _non_blank(v)

    @field_validator("code")
    @classmethod
    def _code_strip(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None


class DepartmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=50)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _non_blank(v)


class DepartmentParentUpdateRequest(BaseModel):
    """부모 부서 변경 (admin). NULL 이면 루트로 만든다."""
    model_config = ConfigDict(extra="forbid")

    parent_id: uuid.UUID | None = None


class DepartmentManagerAssignRequest(BaseModel):
    """부서장 지정 (admin)."""
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


# ---------- 중복 체크 응답 ----------
class DepartmentNameCheckResponse(BaseModel):
    name: str
    available: bool
