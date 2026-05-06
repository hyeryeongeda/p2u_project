"""User ORM model with scrubbed-soft-delete support.

탈퇴 시 login_id, hashed_password, name, department_id, terms_agreed_at
모두 NULL 처리되므로 식별/PII 컬럼은 전부 nullable. login_id 는
NULL 제외 partial index 로 unique 보장 (탈퇴 사용자 재가입 가능).

사번(employee_id) 은 사용하지 않는다. 사용자 식별은 login_id(이메일) 로만.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base


class UserStatus(str, PyEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    DELETED = "DELETED"


class UserRole(str, PyEnum):
    ADMIN = "admin"
    # 부서장(팀장). 부서-매니저 매핑은 department_managers 테이블로.
    MANAGER = "manager"
    # 일반 팀원. 회원가입 기본값.
    ENGINEER = "engineer"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # 탈퇴 시 NULL 처리되는 식별/PII 정보
    login_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # admin 임시 비번 발급 → True. 사용자가 /users/me/password 로 변경 성공 시 False.
    # 클라이언트는 로그인 응답의 이 값을 보고 강제 변경 화면으로 라우팅한다.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False
    )

    # 임시 비번 만료 시각 (admin 발급 시 now+TTL). 만료된 상태로 로그인 시도하면
    # 401 TEMP_PASSWORD_EXPIRED 로 거부 → admin 이 재발급해야 함. 사용자가 정식
    # 비번으로 변경 성공 시 NULL 로 해제. 정상 비번 사용자는 항상 NULL.
    temp_password_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # 성함 (PII): 가입 시 입력, 탈퇴 시 NULL 처리
    name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # 부서 FK. 부서 삭제 시 SET NULL. 탈퇴 시에도 NULL 처리.
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), nullable=False, default=UserRole.ENGINEER
    )
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, name="user_status"),
        nullable=False,
        default=UserStatus.PENDING,
        index=True,
    )

    # 승인/거절 메타
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 약관(이용약관 + 개인정보 수집·이용 통합) 동의 시각.
    # 동의했으면 가입 시점이 들어가고, 탈퇴 시 NULL 처리.
    terms_agreed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # cascade 제거 — 탈퇴해도 도면은 유지 (명세: user_id FK 무결성)
    drawings: Mapped[list["Drawing"]] = relationship(  # noqa: F821
        back_populates="owner",
        foreign_keys="Drawing.user_id",
    )

    department: Mapped["Department | None"] = relationship(  # noqa: F821
        back_populates="users",
        foreign_keys=[department_id],
    )

    __table_args__ = (
        Index(
            "ux_users_login_id_not_null",
            "login_id",
            unique=True,
            postgresql_where="login_id IS NOT NULL",
        ),
    )
