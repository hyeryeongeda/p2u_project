"""Drawing schemas (upload / run / status / result / list / detail)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.drawing import DrawingStatus


# ---------- 업로드 응답 ----------
class DrawingUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    user_id: uuid.UUID
    source_file: str
    input_format: str
    pipeline_route: str | None
    status: DrawingStatus
    created_at: datetime


# ---------- 분석 실행 요청/응답 ----------
class RunAnalysisRequest(BaseModel):
    pipeline_route: str | None = Field(default=None, max_length=10)

    @field_validator("pipeline_route")
    @classmethod
    def _len(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("must be 1-10 characters")
        return v


class RunAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    pipeline_route: str | None
    status: DrawingStatus
    queued_at: datetime | None


# ---------- 상태 조회 응답 ----------
class DrawingStatusResponse(BaseModel):
    """processing/completed/failed 공통. parsed_at은 completed일 때만 채워짐."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    status: DrawingStatus
    pipeline_route: str | None
    parsed_at: datetime | None = None
    updated_at: datetime


# ---------- 결과 조회 응답 ----------
class DrawingResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    pipeline_route: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    result: dict  # {summary, equipment, connections}


# ---------- 도면 상세 (메타만) ----------
class DrawingDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    user_id: uuid.UUID
    source_file: str
    input_format: str
    pipeline_route: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ---------- 도면 목록 아이템 ----------
class DrawingListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    input_format: str
    pipeline_route: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    created_at: datetime


class DrawingListData(BaseModel):
    items: list[DrawingListItem]
    total: int
    skip: int
    limit: int


# ---------- 목록 필터 ----------
class DrawingListQuery(BaseModel):
    status: DrawingStatus | None = None
    pipeline_route: str | None = None
    input_format: str | None = None
    from_date: date | None = None
    to_date: date | None = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=100)
