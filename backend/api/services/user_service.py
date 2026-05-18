"""User (본인) 업무 로직: 비밀번호 변경, 탈퇴, 공유 대상 검색 (async)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.drawing_access_grant import ACTIVE_GRANT_STATUSES, DrawingAccessGrant
from models.user import User, UserRole, UserStatus
from schemas.user import PasswordChangeRequest
from utils.exceptions import (
    AdminSelfDeleteForbidden,
    InvalidCurrentPassword,
    ResourceForbidden,
)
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

    ADMIN 사용자는 본인 탈퇴 불가 — 시스템 운영 끊김 방지. 강등 후 시도하거나
    다른 admin 이 새 admin 을 추가한 뒤 진행할 것.

    명세 컬럼 처리:
      - login_id, hashed_password, name, department_id, terms_agreed_at
        → NULL (PII / 동의 이력 제거)
      - must_change_password, temp_password_expires_at → 기본값으로 리셋
        (어차피 로그인 불가지만 다른 PII 와 함께 정리해 stale 상태 방지)
      - role, id 유지
      - status → DELETED, deleted_at → 현재
      - drawings 는 user_id로 유지 (RESTRICT FK)
    """
    if user.role == UserRole.ADMIN:
        raise AdminSelfDeleteForbidden()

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
    - drawing_id 가 주어지면:
        * drawing_service.get_drawing_or_404 로 존재 검증 (없으면 404).
        * 호출자가 owner 또는 admin 이어야 함 (request_grant 와 동일 권한 모델).
        * 해당 도면 owner 와 status ∈ ACTIVE_GRANT_STATUSES (PENDING_*/APPROVED) 인
          grantee 를 결과에서 제외. REVOKED/REJECTED 는 active 로 보지 않으므로
          재요청 후보로 다시 노출됨 (재요청 가능 여부는 request_grant 의 cooldown 정책이 검증).
    """
    # 순환 import 방지 — drawing_service 가 user 와 무관한 다른 경로로 user_service 를
    # 사용할 가능성을 차단하기 위해 함수 내부에서 lazy import.
    from services import drawing_service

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
        drawing = await drawing_service.get_drawing_or_404(db, drawing_id)
        if (
            current_user.role != UserRole.ADMIN
            and drawing.user_id != current_user.id
        ):
            # owner / admin 이 아니면 — owner 부서 매니저가 정책상 owner 동의 없이
            # 공유 가능하면 검색도 허용 (request_grant 와 동일 권한 모델).
            from services import department_policy_service, permission_service

            allowed_as_manager = False
            owner_dept_id = await db.scalar(
                select(User.department_id).where(User.id == drawing.user_id)
            )
            if owner_dept_id is not None:
                policy = await department_policy_service.get_policy_or_default(
                    db, owner_dept_id
                )
                if (
                    policy.allow_manager_share_without_owner_consent
                    and await permission_service.is_manager_of_chain(
                        db, current_user.id, owner_dept_id
                    )
                ):
                    allowed_as_manager = True
            if not allowed_as_manager:
                raise ResourceForbidden(
                    "Only the drawing owner, admin, or owner-department manager can scope search by drawing"
                )
        # owner 제외 (status==ACTIVE 필터에 의해 DELETED owner 는 이미 제외되지만,
        # ACTIVE owner 본인이 검색 결과에 자기 자신을 grantee 후보로 보는 걸 막는다).
        base = base.where(User.id != drawing.user_id)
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


def mask_email(email: str) -> str:
    """타 본부 사용자 이메일 마스킹.

    'kim.minsu@ssafy.com' -> 'k********@ssafy.com'

    local 의 첫 1자만 노출, 나머지는 '*' 로 대체. domain 은 유지(사내 도메인은
    이미 공개 정보). 비정상 입력(@ 없음/local 빔)은 안전하게 '***' 반환.
    """
    if not email or "@" not in email:
        return "***"
    local, _, domain = email.partition("@")
    if not local:
        return f"***@{domain}"
    return f"{local[0]}{'*' * max(1, len(local) - 1)}@{domain}"


async def list_department_members(
    db: AsyncSession,
    *,
    department_id: uuid.UUID,
    exclude_user_id: uuid.UUID | None = None,
    role: UserRole | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[User], int]:
    """부서의 ACTIVE 멤버 목록.

    호출자 권한 검증은 라우터 레벨에서 수행 (인증된 사용자면 누구나).
    이메일 마스킹은 라우터에서 caller 의 본부와 비교해 결정.

    exclude_user_id: 보통 caller 자기 자신 제외용. 필요 없으면 None.
    role: 지정 시 해당 역할(admin/manager/engineer)만 필터링.
    """
    base = (
        select(User)
        .where(User.status == UserStatus.ACTIVE)
        .where(User.department_id == department_id)
    )
    if exclude_user_id is not None:
        base = base.where(User.id != exclude_user_id)
    if role is not None:
        base = base.where(User.role == role)
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.options(selectinload(User.department))
        .order_by(User.name.asc(), User.login_id.asc())
        .offset(skip)
        .limit(limit)
    )
    return list(result), total


async def get_caller_division_department_ids(
    db: AsyncSession, caller: User
) -> set[uuid.UUID] | None:
    """caller 의 본부(=조직 트리 root) 자손 부서 ID 집합. 검색 결과 마스킹 판정용.

    반환값 의미:
      - None  : admin → 마스킹 안 함 (모든 결과 평문)
      - set   : 본부 자손 부서 집합. 결과 사용자의 department_id 가 이 set 에
                있으면 평문, 아니면 마스킹.
      - 빈 set: caller 가 부서 없음 → 모든 결과 마스킹
    """
    # 순환 import 회피 (permission_service 가 user 관련 헬퍼를 부를 수 있음)
    from services import permission_service

    if caller.role == UserRole.ADMIN:
        return None
    if caller.department_id is None:
        return set()

    chain = await permission_service.get_ancestor_chain(db, caller.department_id)
    root = chain[-1] if chain else caller.department_id
    return await permission_service.get_descendant_department_ids(db, root)
