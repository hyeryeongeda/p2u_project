"""User (본인) 업무 로직: 비밀번호 변경, 탈퇴, 공유 대상 검색 (async)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.drawing import Drawing
from models.drawing_access_grant import ACTIVE_GRANT_STATUSES, DrawingAccessGrant
from models.user import User, UserStatus
from schemas.user import PasswordChangeRequest
from utils.exceptions import InvalidCurrentPassword
from utils.security import hash_password, invalidate_user_sessions, verify_password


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
    # admin 임시 비번을 사용자가 본인 비번으로 교체했으므로 강제 변경 플래그와
    # 만료 시각을 함께 해제. 정상 비번 사용자는 두 컬럼 모두 default(False/NULL).
    user.must_change_password = False
    user.temp_password_expires_at = None
    await db.commit()
    await db.refresh(user)
    # 비번이 바뀌었으므로 이 사용자의 기존 세션을 모두 무효화 — 도난된 토큰이
    # 살아있을 가능성을 차단. 호출자(라우터)는 변경 직후 응답을 보내고, 사용자는
    # 다음 요청부터 새 비번으로 재로그인해 새 토큰을 받아야 한다.
    await invalidate_user_sessions(str(user.id))
    return user


async def delete_me(db: AsyncSession, user: User) -> None:
    """Scrubbed soft delete.

    명세 컬럼 처리:
      - login_id, hashed_password, name, department_id, terms_agreed_at
        → NULL (PII / 동의 이력 제거)
      - must_change_password, temp_password_expires_at → 기본값으로 리셋
        (어차피 로그인 불가지만 다른 PII 와 함께 정리해 stale 상태 방지)
      - role, id 유지
      - status → DELETED, deleted_at → 현재
      - drawings 는 user_id로 유지 (RESTRICT FK)
    """
    user.login_id = None
    user.hashed_password = None
    user.name = None
    user.department_id = None
    user.terms_agreed_at = None
    user.must_change_password = False
    user.temp_password_expires_at = None
    user.status = UserStatus.DELETED
    user.deleted_at = datetime.now(timezone.utc)

    await db.commit()


async def search_users_for_share(
    db: AsyncSession,
    current_user: User,
    *,
    q: str,
    department_id: uuid.UUID | None = None,
    drawing_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[User], int]:
    """도면 공유 자동완성용 사용자 검색.

    - q 는 name / login_id 부분 일치 (ilike, OR). 라우터에서 min_length=2 강제.
    - status==ACTIVE 인 사용자만 (DELETED/PENDING/REJECTED 제외). 자기 자신 제외.
    - drawing_id 가 주어지면: 해당 도면 owner + 이미 ACTIVE grant 보유자 제외.
      (request_grant 가 422 로 떨궈낼 후보를 검색 단계에서 미리 거름 — UX 보조.)
    """
    like = f"%{q.strip()}%"
    base = (
        select(User)
        .where(User.status == UserStatus.ACTIVE)
        .where(User.id != current_user.id)
        .where(or_(User.name.ilike(like), User.login_id.ilike(like)))
    )
    if department_id is not None:
        base = base.where(User.department_id == department_id)

    if drawing_id is not None:
        owner_id = await db.scalar(
            select(Drawing.user_id).where(Drawing.id == drawing_id)
        )
        if owner_id is not None:
            base = base.where(User.id != owner_id)
        base = base.where(
            ~User.id.in_(
                select(DrawingAccessGrant.grantee_user_id).where(
                    DrawingAccessGrant.drawing_id == drawing_id,
                    DrawingAccessGrant.status.in_(ACTIVE_GRANT_STATUSES),
                )
            )
        )

    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.options(selectinload(User.department))
        .order_by(User.name.asc(), User.login_id.asc())
        .offset(skip)
        .limit(limit)
    )
    return list(result), total
