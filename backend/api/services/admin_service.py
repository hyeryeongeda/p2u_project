"""Admin business logic: 가입 승인/거절/조회 (async)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User, UserStatus
from utils.exceptions import InvalidStatusTransition, NotFound


async def _get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


async def list_pending(
    db: AsyncSession, skip: int = 0, limit: int = 20
) -> tuple[list[User], int]:
    base = select(User).where(User.status == UserStatus.PENDING)
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.order_by(User.created_at.asc()).offset(skip).limit(limit)
    )
    items = list(result)
    return items, total


async def list_users(
    db: AsyncSession,
    *,
    status: UserStatus | None = None,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[User], int]:
    base = select(User)
    if status is not None:
        base = base.where(User.status == status)
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.order_by(User.created_at.desc()).offset(skip).limit(limit)
    )
    items = list(result)
    return items, total


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    return await _get_user_or_404(db, user_id)


async def approve_user(
    db: AsyncSession, target_id: uuid.UUID, admin: User
) -> User:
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
