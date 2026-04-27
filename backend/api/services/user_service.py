"""User (본인) 업무 로직: 비밀번호 변경, 탈퇴 (async)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User, UserStatus
from schemas.user import UserUpdateRequest
from utils.security import hash_password


async def update_me(
    db: AsyncSession, user: User, payload: UserUpdateRequest
) -> User:
    """명세: password만 수정 가능. 나머지 필드는 스키마 단에서 거절됨."""
    if payload.password is not None:
        user.hashed_password = hash_password(payload.password)

    await db.commit()
    await db.refresh(user)
    return user


async def delete_me(db: AsyncSession, user: User) -> None:
    """Scrubbed soft delete.

    명세 컬럼 처리:
      - login_id, hashed_password, employee_id, name, department_id,
        terms_agreed_at → NULL (PII / 동의 이력 제거)
      - role, id 유지
      - status → DELETED, deleted_at → 현재
      - drawings 는 user_id로 유지 (RESTRICT FK)
    """
    user.login_id = None
    user.hashed_password = None
    user.employee_id = None
    user.name = None
    user.department_id = None
    user.terms_agreed_at = None
    user.status = UserStatus.DELETED
    user.deleted_at = datetime.now(timezone.utc)

    await db.commit()
