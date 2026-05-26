"""DrawingAccessGrant: 도면 공유(권한 부여) 요청 + 승인 워크플로우.

상태 머신:
  None
   → PENDING_LEAD       (intra-team, 매니저 승인 필요)
   → PENDING_CHIEF      (cross-team, LCA 매니저 승인 필요)
   → APPROVED           (즉시 자동 승인 또는 매니저가 승인)
PENDING_* → APPROVED | REJECTED
APPROVED  → REVOKED

REJECTED / REVOKED 는 history. 같은 (drawing, grantee) 의 재요청은 새 row.
활성 상태(PENDING_*, APPROVED) 는 partial unique 로 유일성 보장.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Text,
    func,
    inspect,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.orm.attributes import NO_VALUE

from models.base import Base


class DrawingGrantStatus(str, PyEnum):
    PENDING_LEAD = "PENDING_LEAD"
    PENDING_CHIEF = "PENDING_CHIEF"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


# 활성 상태 (in-flight 또는 부여됨). DB partial unique 와 동일 집합.
ACTIVE_GRANT_STATUSES: tuple[DrawingGrantStatus, ...] = (
    DrawingGrantStatus.PENDING_LEAD,
    DrawingGrantStatus.PENDING_CHIEF,
    DrawingGrantStatus.APPROVED,
)


class DrawingGrantScope(str, PyEnum):
    INTRA_TEAM = "INTRA_TEAM"
    CROSS_TEAM = "CROSS_TEAM"
    # owner 자기 자신 부서가 LEAD 권한자라서 즉시 자동 승인된 경우 등
    OWNER_SELF = "OWNER_SELF"


class DrawingAccessGrant(Base):
    __tablename__ = "drawing_access_grants"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    drawing_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("drawings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    grantee_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # 보통 도면 owner. owner 이외(admin)도 요청 가능.
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    # 최종 승인/거절자. 자동 승인이면 owner 본인 또는 NULL.
    approver_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    status: Mapped[DrawingGrantStatus] = mapped_column(
        Enum(DrawingGrantStatus, name="drawing_grant_status"),
        nullable=False,
        index=True,
    )
    scope: Mapped[DrawingGrantScope] = mapped_column(
        Enum(DrawingGrantScope, name="drawing_grant_scope"),
        nullable=False,
    )

    # CROSS_TEAM 일 때 두 사용자의 LCA 부서 (승인자 판정용 스냅샷)
    lca_department_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
    )

    # 만료. NULL 이면 영구.
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    drawing: Mapped["Drawing"] = relationship(  # noqa: F821
        foreign_keys=[drawing_id],
    )
    grantee: Mapped["User"] = relationship(  # noqa: F821
        foreign_keys=[grantee_user_id],
    )
    requester: Mapped["User | None"] = relationship(  # noqa: F821
        foreign_keys=[requested_by],
    )

    def _loaded_grantee(self):
        grantee = inspect(self).attrs.grantee.loaded_value
        return None if grantee is NO_VALUE else grantee

    def _loaded_drawing(self):
        drawing = inspect(self).attrs.drawing.loaded_value
        return None if drawing is NO_VALUE else drawing

    def _loaded_requester(self):
        requester = inspect(self).attrs.requester.loaded_value
        return None if requester is NO_VALUE else requester

    @property
    def requested_by_name(self) -> str | None:
        requester = self._loaded_requester()
        return requester.name if requester is not None else None

    @property
    def grantee_user_name(self) -> str | None:
        grantee = self._loaded_grantee()
        return grantee.name if grantee is not None else None

    @property
    def grantee_user_email(self) -> str | None:
        grantee = self._loaded_grantee()
        return grantee.login_id if grantee is not None else None

    @property
    def grantee_department_name(self) -> str | None:
        grantee = self._loaded_grantee()
        if grantee is None:
            return None

        department = inspect(grantee).attrs.department.loaded_value
        if department is NO_VALUE:
            return None

        return department.name if department is not None else None

    @property
    def drawing_no(self) -> str | None:
        drawing = self._loaded_drawing()
        return drawing.drawing_no if drawing is not None else None

    @property
    def drawing_original_filename(self) -> str | None:
        drawing = self._loaded_drawing()
        return drawing.original_filename if drawing is not None else None

    __table_args__ = (
        CheckConstraint(
            "expires_at IS NULL OR expires_at > created_at",
            name="ck_grants_expires_after_created",
        ),
        Index(
            "ux_drawing_access_grants_active",
            "drawing_id",
            "grantee_user_id",
            unique=True,
            postgresql_where=(
                "status IN ('PENDING_LEAD','PENDING_CHIEF','APPROVED')"
            ),
        ),
    )
