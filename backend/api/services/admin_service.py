"""Admin business logic: 가입 승인/거절/조회 (async)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from config import settings
from models.user import User, UserRole, UserStatus
from services import department_service
from utils.exceptions import (
    AdminSelfActionForbidden,
    AdminTargetProtected,
    InvalidStatusTransition,
    NotFound,
)
from utils.security import generate_temp_password, hash_password, invalidate_user_sessions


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


async def reset_password(
    db: AsyncSession, target_id: uuid.UUID, admin: User
) -> tuple[User, str]:
    """admin 이 비밀번호를 잊은 사용자에게 임시 비밀번호를 발급한다.

    반환: (target_user, temp_password_plaintext).
    평문 비밀번호는 응답으로 단 한 번 반환되며, 그 이후로는 어디에도 저장
    되지 않는다 (해시만 users.hashed_password 에 저장). admin 이 사내
    채널로 사용자에게 전달.

    제약:
      - 자기 자신은 불가 (admin 본인은 /users/me/password 사용)
      - DELETED 사용자는 불가
      - status 가 ACTIVE 인 사용자만 가능 (PENDING/REJECTED 는 로그인 자체가
        불가하므로 임시 비번 발급의 의미가 없음)
    """
    if target_id == admin.id:
        raise AdminSelfActionForbidden()

    user = await _get_user_or_404(db, target_id)

    if user.status == UserStatus.DELETED:
        raise InvalidStatusTransition("Cannot reset password for a DELETED user.")
    if user.status != UserStatus.ACTIVE:
        raise InvalidStatusTransition(
            f"Cannot reset password for user with status '{user.status.value}'. "
            "Only ACTIVE users can receive a temporary password."
        )

    temp_password = generate_temp_password()
    user.hashed_password = hash_password(temp_password)
    user.must_change_password = True
    user.temp_password_expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=settings.TEMP_PASSWORD_TTL_SECONDS
    )

    await db.commit()
    await db.refresh(user)
    # 비번 해시가 바뀌었으니 이 사용자의 기존 세션을 모두 무효화. 분실/탈취된
    # 사용자가 여전히 살아있는 토큰으로 API 를 호출하지 못하도록 강제 로그아웃.
    await invalidate_user_sessions(str(user.id))
    return user, temp_password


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
    # must_change_password / temp_password_expires_at 도 함께 정리 — 로그인은
    # 어차피 막히지만 stale True 상태가 admin 콘솔/리포트에서 헷갈리지 않도록.
    user.must_change_password = False
    user.temp_password_expires_at = None
    user.status = UserStatus.DELETED
    user.deleted_at = datetime.now(timezone.utc)
    await db.commit()
