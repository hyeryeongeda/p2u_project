"""Department(부서) ORM 모델.

회원가입 시 사용자가 소속 부서를 지정한다. 부서는 Admin이 관리한다.
부서가 삭제(혹은 사용자 탈퇴)되어도 사용자 레코드는 유지하기 위해
users.department_id 는 ondelete=SET NULL.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # 부서명 (예: "공정기술팀"). 표시 + 식별용.
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    # 부서 코드 (예: "ENG-001"). 사번 prefix 등 사내 코드 매핑용. Optional.
    code: Mapped[str | None] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    users: Mapped[list["User"]] = relationship(  # noqa: F821
        back_populates="department",
        foreign_keys="User.department_id",
    )

    __table_args__ = (
        Index("ux_departments_name", "name", unique=True),
        Index("ux_departments_code_not_null", "code", unique=True,
              postgresql_where="code IS NOT NULL"),
    )
