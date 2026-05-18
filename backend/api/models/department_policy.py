"""DepartmentPolicy: 부서별 권한 운용 정책.

각 부서가 도면 공유 요청을 어떻게 처리할지 결정하는 설정.
- 공유 단위 (개인 / 팀)
- 자동 승인 여부 (같은 부서 / 다른 부서)
- 거절 후 재요청 허용 여부 + 쿨다운
- grant 만료 기간 cap / 기본값

owner 부서의 정책을 평가한다 (도면 소유자 부서 기준).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base


class DrawingShareMode(str, PyEnum):
    """도면 공유 단위.

    - INDIVIDUAL : owner 가 grantee_user_id 를 지정해 1:1 공유 (기본).
    - TEAM       : owner 부서의 ACTIVE 멤버 전원에게 일괄 공유. 요청 페이로드의
                   grantee_user_id 는 무시되며, owner 본인과 이미 active grant
                   를 보유한 사용자는 자동 제외.
    """
    INDIVIDUAL = "INDIVIDUAL"
    TEAM = "TEAM"


class DepartmentPolicy(Base):
    __tablename__ = "department_policies"

    department_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # 도면 공유 단위. 부서장이 정책으로 결정.
    share_mode: Mapped[DrawingShareMode] = mapped_column(
        Enum(DrawingShareMode, name="drawing_share_mode"),
        nullable=False,
        server_default=DrawingShareMode.INDIVIDUAL.value,
        default=DrawingShareMode.INDIVIDUAL,
    )

    # 같은 부서 내 공유 시 매니저 승인 없이 자동 승인할지
    auto_approve_intra_team: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False
    )
    # 다른 부서로 공유 시 LCA 매니저 승인 없이 자동 승인할지
    auto_approve_cross_team: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False
    )
    # 매니저가 owner 동의 없이 owner 부서 도면을 직접 공유할 수 있는지.
    # 기본 TRUE — 매니저는 부서 도면을 대신 공유할 권한이 있다고 본다.
    # FALSE 면 owner 본인만 공유 요청 가능 (기존 엄격 모드).
    allow_manager_share_without_owner_consent: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True
    )
    # 거절 후 같은 (drawing, grantee) 로 재요청 허용 여부
    allow_re_request_after_reject: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true", default=True
    )
    # 거절 후 재요청 쿨다운 (시간). 0 이면 즉시 가능.
    re_request_cooldown_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    # grant 만료 cap (일). NULL 이면 영구 grant 도 허용.
    max_grant_duration_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    # 만료 미지정 요청의 기본값 (일). NULL 이면 영구.
    default_grant_duration_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )

    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    department: Mapped["Department"] = relationship(  # noqa: F821
        back_populates="policy",
        foreign_keys=[department_id],
    )

    __table_args__ = (
        CheckConstraint(
            "re_request_cooldown_hours >= 0",
            name="ck_dept_policy_cooldown_nonneg",
        ),
        CheckConstraint(
            "max_grant_duration_days IS NULL OR max_grant_duration_days > 0",
            name="ck_dept_policy_max_pos",
        ),
        CheckConstraint(
            "default_grant_duration_days IS NULL OR default_grant_duration_days > 0",
            name="ck_dept_policy_default_pos",
        ),
    )
