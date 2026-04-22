"""Admin business logic: 가입 승인/거절/조회."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.user import User, UserStatus
from utils.exceptions import InvalidStatusTransition, NotFound


def _get_user_or_404(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


def list_pending(db: Session, skip: int = 0, limit: int = 20) -> tuple[list[User], int]:
    base = select(User).where(User.status == UserStatus.PENDING)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        db.scalars(base.order_by(User.created_at.asc()).offset(skip).limit(limit))
    )
    return items, total


def list_users(
    db: Session,
    *,
    status: UserStatus | None = None,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[User], int]:
    base = select(User)
    if status is not None:
        base = base.where(User.status == status)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        db.scalars(base.order_by(User.created_at.desc()).offset(skip).limit(limit))
    )
    return items, total


def get_user(db: Session, user_id: uuid.UUID) -> User:
    return _get_user_or_404(db, user_id)


def approve_user(db: Session, target_id: uuid.UUID, admin: User) -> User:
    user = _get_user_or_404(db, target_id)
    if user.status != UserStatus.PENDING:
        raise InvalidStatusTransition(
            f"Cannot approve user with status '{user.status.value}'. "
            "Only PENDING users can be approved."
        )

    user.status = UserStatus.ACTIVE
    user.approved_by = admin.id
    user.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return user


def reject_user(
    db: Session,
    target_id: uuid.UUID,
    admin: User,
    reason: str | None = None,
) -> User:
    user = _get_user_or_404(db, target_id)
    if user.status != UserStatus.PENDING:
        raise InvalidStatusTransition(
            f"Cannot reject user with status '{user.status.value}'. "
            "Only PENDING users can be rejected."
        )

    user.status = UserStatus.REJECTED
    user.rejected_by = admin.id
    user.rejected_at = datetime.now(timezone.utc)
    user.rejection_reason = reason
    db.commit()
    db.refresh(user)
    return user
