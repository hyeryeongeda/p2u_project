"""User (본인) 업무 로직: 비밀번호 변경, 탈퇴 (async)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User, UserStatus
from schemas.user import PasswordChangeRequest
from utils.exceptions import InvalidCurrentPassword
from utils.security import hash_password, verify_password


async def change_password(
    db: AsyncSession, user: User, payload: PasswordChangeRequest
) -> User:
    """본인 비밀번호 변경.

    세션 탈취/CSRF 방어: 새 비밀번호로 교체하기 전에 current_password 가
    현재 저장된 해시와 일치하는지 검증한다.
    """
    if not verify_password(payload.current_password, user.hashed_password):
        raise InvalidCurrentPassword()

    user.hashed_password = hash_password(payload.new_password)
    await db.commit()
    await db.refresh(user)
    return user


async def delete_me(db: AsyncSession, user: User) -> None:
    """Scrubbed soft delete.

    명세 컬럼 처리:
      - login_id, hashed_password, name, department_id, terms_agreed_at
        → NULL (PII / 동의 이력 제거)
      - role, id 유지
      - status → DELETED, deleted_at → 현재
      - drawings 는 user_id로 유지 (RESTRICT FK)
    """
    user.login_id = None
    user.hashed_password = None
    user.name = None
    user.department_id = None
    user.terms_agreed_at = None
    user.status = UserStatus.DELETED
    user.deleted_at = datetime.now(timezone.utc)

    await db.commit()
