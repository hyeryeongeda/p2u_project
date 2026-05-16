"""Notification ORM model.

사용자에게 비동기로 알리는 이벤트 레코드 (도면 분석 완료, grant 요청/승인/거절).

설계:
- recipient 한 명 당 1행 — 한 이벤트가 N명에게 가면 N행이 생성된다 (fan-out 저장).
- payload 는 알림 시점 스냅샷(JSONB) — 이후 grant 가 취소되거나 user 가 rename 돼도
  알림 본문은 안정.
- TTL 없음(무기한 보관). 추후 cron 정리 가능.
- 활성 publish 와 무관하게 row 자체가 SoT — SSE 연결이 끊긴 동안 발생한 알림은
  재접속 시 `?since=` 또는 `Last-Event-ID` 로 백필.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Boolean, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class NotificationType(str, PyEnum):
    DRAWING_COMPLETED = "drawing.completed"
    GRANT_REQUESTED = "grant.requested"
    GRANT_APPROVED = "grant.approved"
    GRANT_REJECTED = "grant.rejected"


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    recipient_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    type: Mapped[NotificationType] = mapped_column(
        Enum(
            NotificationType,
            name="notification_type",
            values_callable=lambda enum: [e.value for e in enum],
        ),
        nullable=False,
    )

    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)

    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        Index(
            "ix_notifications_recipient_unread",
            "recipient_id",
            "created_at",
            postgresql_where="is_read = false",
        ),
    )
