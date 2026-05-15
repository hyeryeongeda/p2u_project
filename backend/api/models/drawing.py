"""Drawing ORM model.

명세: drawings 테이블 하나가 업로드된 파일 + 분석 작업 + 분석 결과를 모두 담는다.
따라서 DrawingResult 테이블은 없음.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, LargeBinary, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base


class DrawingStatus(str, PyEnum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class Drawing(Base):
    __tablename__ = "drawings"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),  # 탈퇴해도 도면 유지
        nullable=False,
        index=True,
    )

    # 도면 번호 (미입력 시 서비스 레이어에서 자동 생성). NULL 허용 X, unique
    drawing_no: Mapped[str] = mapped_column(String(50), nullable=False)

    # 저장된 파일 경로
    source_file: Mapped[str] = mapped_column(String(500), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    input_format: Mapped[str] = mapped_column(String(10), nullable=False)  # PDF/PNG/JPG/TIFF/DWG
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    pipeline_route: Mapped[str | None] = mapped_column(String(10), nullable=True)

    # 추론 엔진 식별자 (ml.engines.REGISTRY 의 키). NULL 이면 dispatcher 가 default ("v21") 사용.
    engine: Mapped[str | None] = mapped_column(String(20), nullable=True)

    status: Mapped[DrawingStatus] = mapped_column(
        Enum(DrawingStatus, name="drawing_status"),
        default=DrawingStatus.UPLOADED,
        nullable=False,
        index=True,
    )

    # 분석 결과 (status == COMPLETED 일 때만 채워짐)
    # 표준 구조: {"schema_version": str, "scene": {width,height},
    #            "nodes": [...], "edges": [...], "_meta": {...}}
    # 자세한 필드 정의는 schemas/drawing.py 의 AnalysisResult 참고.
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # 프론트 10-class 화이트리스트로 필터링한 결과 캐시. NULL = 미생성.
    # /result 첫 호출 시 utils.symbol_remap.filter_to_frontend_classes 결과를 저장,
    # 이후 호출은 이 값을 직접 반환. 새 분석 시작/완료 시 NULL 로 invalidate.
    result_filtered: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # 분석 결과를 원본 위에 합성한 오버레이 JPG (BYTEA).
    # services/overlay_service.py 가 첫 요청 시 lazy 생성 → DB + 파일캐시 dual-write.
    # NULL = 아직 생성 안 됨. 디스크 캐시가 사라져도 DB 에서 복원 가능.
    # `deferred=True` — 일반 조회(목록/상세/상태)에서는 가져오지 않고 명시적 load 시에만 fetch.
    overlay_image: Mapped[bytes | None] = mapped_column(
        LargeBinary, nullable=True, deferred=True
    )

    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Celery task id of the currently/lastly enqueued analysis run.
    # cancel API 가 worker 작업을 revoke 할 때 사용. 새 run 시작 시 갱신.
    celery_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    owner: Mapped["User"] = relationship(  # noqa: F821
        back_populates="drawings", foreign_keys=[user_id]
    )

    __table_args__ = (
        Index("ux_drawings_drawing_no", "drawing_no", unique=True),
    )
