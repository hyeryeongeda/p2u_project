import uuid
from datetime import datetime
from sqlalchemy import String, Integer, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.base import TimestampMixin


class DrawingResult(Base, TimestampMixin):
    __tablename__ = "drawing_results"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("drawings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="도면 FK",
    )
    pipeline_route: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="cad/ocr 등",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        index=True,
        comment="pending/running/done/failed",
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, comment="파싱 버전")
    result: Mapped[dict | None] = mapped_column(JSONB, comment="M9 분석 결과")
    error_message: Mapped[str | None] = mapped_column(Text, comment="실패 사유")
    parsed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="파싱 완료 시각",
    )

    # 관계 설정
    drawing: Mapped["Drawing"] = relationship(back_populates="results")