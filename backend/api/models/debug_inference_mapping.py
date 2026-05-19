"""DebugInferenceMapping ORM model.

USE_DUMMY_INFERENCE 디버그 모드에서, 도면 원본 파일의 sha256 별로 띄울
결과 JSON 과 시뮬 진행 시간을 미리 등록해 두는 매핑 테이블.

워커는 sleep 시작 전에 sha256 을 키로 이 테이블을 조회한다:
  - hit  : result_json 을 결과로 사용. duration_seconds 가 NULL 이 아니면
           DEBUG_INFERENCE_DURATION_SECONDS 대신 그 값으로 시뮬 진행률을 분배.
  - miss : 다음 fallback (JSON 매핑 파일 → JSON_PATH → 기존 result → 최근 COMPLETED)

다중 row 사용 — 도면 한 개당 한 row, sha256 이 PK 라 한 도면은 단일 override.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class DebugInferenceMapping(Base):
    __tablename__ = "debug_inference_mappings"

    # 원본 파일(drawing.source_file) 의 sha256 hex (64자).
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)

    # 디버그 모드에서 띄울 결과. schemas/drawing.py 의 AnalysisResult 형식.
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False)

    # 이 매핑에서 쓸 시뮬 시간(초). NULL 이면 settings.DEBUG_INFERENCE_DURATION_SECONDS.
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 메모용 — 운영 로직은 사용하지 않음.
    source_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
