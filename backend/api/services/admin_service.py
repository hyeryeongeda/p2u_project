"""Admin business logic: 가입 승인/거절/조회 (async)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.user import User, UserRole, UserStatus
from services import department_service
from utils.exceptions import (
    AdminSelfActionForbidden,
    AdminTargetProtected,
    InvalidStatusTransition,
    NotFound,
)


async def _get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.scalar(
        select(User)
        .options(selectinload(User.department))
        .where(User.id == user_id)
    )
    if user is None:
        raise NotFound("User not found")
    return user


async def list_pending(
    db: AsyncSession, skip: int = 0, limit: int = 20
) -> tuple[list[User], int]:
    base = select(User).where(User.status == UserStatus.PENDING)
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.options(selectinload(User.department))
        .order_by(User.created_at.asc())
        .offset(skip)
        .limit(limit)
    )
    items = list(result)
    return items, total


async def list_users(
    db: AsyncSession,
    *,
    status: UserStatus | None = None,
    department_id: uuid.UUID | None = None,
    role: UserRole | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[User], int]:
    base = select(User)
    if status is not None:
        base = base.where(User.status == status)
    if department_id is not None:
        base = base.where(User.department_id == department_id)
    if role is not None:
        base = base.where(User.role == role)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(or_(User.name.ilike(like), User.login_id.ilike(like)))
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.options(selectinload(User.department))
        .order_by(User.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    items = list(result)
    return items, total


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    return await _get_user_or_404(db, user_id)


async def approve_user(
    db: AsyncSession, target_id: uuid.UUID, admin: User
) -> User:
    if target_id == admin.id:
        raise AdminSelfActionForbidden()
    user = await _get_user_or_404(db, target_id)
    if user.status != UserStatus.PENDING:
        raise InvalidStatusTransition(
            f"Cannot approve user with status '{user.status.value}'. "
            "Only PENDING users can be approved."
        )

    user.status = UserStatus.ACTIVE
    user.approved_by = admin.id
    user.approved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)
    return user


async def reject_user(
    db: AsyncSession,
    target_id: uuid.UUID,
    admin: User,
    reason: str | None = None,
) -> User:
    if target_id == admin.id:
        raise AdminSelfActionForbidden()
    user = await _get_user_or_404(db, target_id)
    if user.status != UserStatus.PENDING:
        raise InvalidStatusTransition(
            f"Cannot reject user with status '{user.status.value}'. "
            "Only PENDING users can be rejected."
        )

    user.status = UserStatus.REJECTED
    user.rejected_by = admin.id
    user.rejected_at = datetime.now(timezone.utc)
    user.rejection_reason = reason
    await db.commit()
    await db.refresh(user)
    return user


async def update_user(
    db: AsyncSession,
    target_id: uuid.UUID,
    admin: User,
    *,
    name: str | None = None,
    department_id: uuid.UUID | None = None,
    role: UserRole | None = None,
) -> User:
    """admin 이 사용자 정보를 수정 (이름/부서/역할).

    DELETED 사용자는 수정 불가. 자기 자신의 role 변경은 차단(권한 회수 사고 방지).
    department_id 가 주어지면 부서 존재 여부를 검증.
    """
    user = await _get_user_or_404(db, target_id)

    if user.status == UserStatus.DELETED:
        raise InvalidStatusTransition("Cannot modify a DELETED user.")

    if name is not None:
        user.name = name

    if department_id is not None:
        await department_service.ensure_exists(db, department_id)
        user.department_id = department_id

    if role is not None:
        if target_id == admin.id and role != admin.role:
            # 자기 자신의 role 회수/변경은 차단 (락아웃 방지)
            raise AdminSelfActionForbidden()
        user.role = role

    await db.commit()
    await db.refresh(user)
    return user


async def delete_user(
    db: AsyncSession, target_id: uuid.UUID, admin: User
) -> None:
    """admin 이 사용자(role != admin)를 scrubbed soft delete.

    user_service.delete_me 와 동일한 스크럽 규칙: PII/식별 컬럼 NULL,
    status=DELETED, deleted_at=now. role 은 보존, drawings 는 user_id 유지.
    """
    if target_id == admin.id:
        raise AdminSelfActionForbidden()

    user = await _get_user_or_404(db, target_id)

    if user.role == UserRole.ADMIN:
        raise AdminTargetProtected()
    if user.status == UserStatus.DELETED:
        raise InvalidStatusTransition("User is already deleted.")

    user.login_id = None
    user.hashed_password = None
    user.name = None
    user.department_id = None
    user.terms_agreed_at = None
    user.status = UserStatus.DELETED
    user.deleted_at = datetime.now(timezone.utc)
    await db.commit()
