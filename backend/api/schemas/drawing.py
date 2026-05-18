"""Drawing schemas (upload / run / status / result / list / detail)."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.drawing import DrawingStatus


# ---------- 분석 결과 (drawings.result JSONB) ----------
# pp(=pid_extract) 의 backend.json 과 dummy 결과가 공유하는 표준 구조.
# extra="allow" 로 둬서 pp 가 미래에 필드를 추가해도 응답이 깨지지 않게 한다.

class SceneSize(BaseModel):
    model_config = ConfigDict(extra="allow")
    width: int
    height: int


class SymbolNode(BaseModel):
    """검출된 도면 심볼(노드).

    v21 backend.json 은 id/x/y/width/height 직접 노출. exec_v3(pid 엔진)는
    node_id/bbox_px/category 형식. 둘 다 응답으로 통과시키기 위해 핵심 필드는
    optional 로 두고, extra='allow' 로 bbox_px/fine_class 등 추가 키를 유지한다.
    """
    model_config = ConfigDict(extra="allow")
    id: str | None = None
    type: str | None = None
    category: str | None = None      # VALVE / PUMP / INSTRUMENT / EQUIPMENT / FITTING / ...
    symbol_type: str | None = None
    class_name: str | None = None
    tag: str | None = None
    x: float | None = None
    y: float | None = None
    width: float | None = None
    height: float | None = None
    rotation: float | None = None
    confidence: float | None = None
    label: str | None = None


class ConnectionEdge(BaseModel):
    """심볼 간 배관/연결선.

    v21 은 source/target 또는 from/to, exec_v3 는 edge_id/from_node/to_node/
    polyline_px 를 사용하므로 공통 필드만 optional 로 검증하고 나머지는 통과시킨다.
    """
    model_config = ConfigDict(extra="allow")
    id: str | None = None
    source: str | None = None
    target: str | None = None
    direction: str = "undirected"


class InferenceMeta(BaseModel):
    """운영/디버깅 메타. backend.json 의 `_meta` 키."""
    model_config = ConfigDict(extra="allow")
    model: str | None = None
    device: str | None = None
    line_source: str | None = None  # "pdf_vector" | "hough"
    totals: dict[str, int] = Field(default_factory=dict)
    warnings: list = Field(default_factory=list)


class AnalysisResult(BaseModel):
    """drawings.result JSONB 의 표준 구조.

    v21 backend.json 과 exec_v3 graph.json 둘 다 통과. 핵심 필드 nodes/edges 만
    가볍게 검증하고 image_size_px, groups, stats 등은 extra='allow' 로 유지한다.
    """
    model_config = ConfigDict(extra="allow", populate_by_name=True)
    schema_version: str | None = None
    scene: SceneSize | None = None
    nodes: list[SymbolNode] = Field(default_factory=list)
    edges: list[ConnectionEdge] = Field(default_factory=list)
    meta: InferenceMeta | None = Field(default=None, alias="_meta")


# ---------- 업로드 응답 ----------
class DrawingUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    original_filename: str | None
    user_id: uuid.UUID
    source_file: str
    input_format: str
    pipeline_route: str | None
    engine: str | None
    status: DrawingStatus
    created_at: datetime


# ---------- 분석 실행 요청/응답 ----------
class RunAnalysisRequest(BaseModel):
    pipeline_route: str | None = Field(default=None, max_length=10)
    # engine override — None 이면 drawing.engine 그대로 (없으면 default).
    engine: str | None = Field(default=None, max_length=20)

    @field_validator("pipeline_route")
    @classmethod
    def _len(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("must be 1-10 characters")
        return v

    @field_validator("engine")
    @classmethod
    def _engine_strip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        return v or None


class RunAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    original_filename: str | None
    pipeline_route: str | None
    engine: str | None
    status: DrawingStatus
    queued_at: datetime | None


# ---------- 세부 진행 ----------
class ProgressDetail(BaseModel):
    """스테이지 내 세부 진행. step은 프론트 매핑용 canonical snake_case key."""
    step: str
    message: str | None = None
    current: int | None = None
    total: int | None = None


# ---------- 상태 조회 응답 ----------
class DrawingStatusResponse(BaseModel):
    """processing/completed/failed 공통. parsed_at은 completed일 때만 채워짐.

    progress: 0~100 정수. Redis에서 조회. 갱신 전이거나 PROCESSING 아닐 때 0.
    progress_detail: 스테이지 내 세부 진행 (pid 엔진 한정, 없으면 null).
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    original_filename: str | None
    status: DrawingStatus
    pipeline_route: str | None
    engine: str | None
    progress: int = 0
    progress_detail: ProgressDetail | None = None
    parsed_at: datetime | None = None
    updated_at: datetime


# ---------- 결과 조회 응답 ----------
class DrawingResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    original_filename: str | None
    pipeline_route: str | None
    engine: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    result: AnalysisResult | None


# ---------- 도면 상세 (메타만) ----------
class DrawingDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    original_filename: str | None
    user_id: uuid.UUID
    source_file: str
    input_format: str
    pipeline_route: str | None
    engine: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ---------- 도면 목록 아이템 ----------
class DrawingUpdateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=240)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("title must not be blank")
        return v


class DrawingListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    original_filename: str | None
    user_id: uuid.UUID
    owner_name: str | None = None
    input_format: str
    pipeline_route: str | None
    engine: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    created_at: datetime


# ---------- 결과 메타 응답 ----------
class DrawingResultMetaResponse(BaseModel):
    """결과 _meta 만 추출. nodes/edges 큰 도면에서 페이로드 절약 + 모델 비교 화면 용도.

    `meta` 는 result["_meta"] 그대로 — 현재 키: engine/model/device/line_source/totals/warnings.
    `_meta` 가 없는 옛 도면 (engine 리팩토링 이전) 은 meta=null.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    drawing_no: str
    engine: str | None
    status: DrawingStatus
    parsed_at: datetime | None
    meta: dict | None = None


# ---------- 엔진 목록 응답 ----------
class EngineInfo(BaseModel):
    """ml.engines.list_engines() 결과의 한 항목."""
    name: str                       # "v21"
    weights: str                    # "v21_best.pt"
    weight_files: list[str] = Field(default_factory=list)
    required_weight_files: list[str] = Field(default_factory=list)
    supported_inputs: list[str]     # ["DXF","DWG","JPEG","JPG","PDF","PNG","TIF","TIFF"]
    default: bool                   # 이 엔진이 dispatcher 의 default 인지
