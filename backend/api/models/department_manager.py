"""DepartmentManager: 부서-매니저 다대다 매핑.

한 부서에 매니저 여러 명, 한 사람이 여러 부서의 매니저 가능.
실제 user.role == MANAGER 여부 검증은 service 레이어 책임.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base


class DepartmentManager(Base):
    __tablename__ = "department_managers"

    department_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    # 누가 어떤 user 를 매니저로 지정했는지 (admin)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    department: Mapped["Department"] = relationship(  # noqa: F821
        back_populates="manager_links",
        foreign_keys=[department_id],
    )
    user: Mapped["User"] = relationship(  # noqa: F821
        foreign_keys=[user_id],
    )
