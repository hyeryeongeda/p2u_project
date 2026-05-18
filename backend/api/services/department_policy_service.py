"""부서별 권한 정책 (async).

정책 row 가 없는 부서는 메모리상 default 인스턴스로 동작 — DB 비우는 부담 없음.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from models.department_policy import DepartmentPolicy, DrawingShareMode
from models.user import User


DEFAULT_POLICY_FIELDS = {
    "share_mode": DrawingShareMode.INDIVIDUAL,
    "auto_approve_intra_team": False,
    "auto_approve_cross_team": False,
    "allow_manager_share_without_owner_consent": True,
    "allow_re_request_after_reject": True,
    "re_request_cooldown_hours": 0,
    "max_grant_duration_days": None,
    "default_grant_duration_days": None,
}


def make_default(dept_id: uuid.UUID | None = None) -> DepartmentPolicy:
    """저장하지 않는 transient default 정책 객체.

    owner 부서가 NULL 인 엣지 케이스(탈퇴 직전 등) 에서도 정책 평가만
    하고 버릴 때 dept_id=None 으로 호출. DB 에 commit 하지 않으면 SA
    가 nullable 검증을 트리거하지 않으므로 안전.
    """
    return DepartmentPolicy(department_id=dept_id, **DEFAULT_POLICY_FIELDS)


# 하위 호환 alias (이전 _make_default 호출자가 있을 수 있음)
_make_default = make_default


async def get_policy_or_default(
    db: AsyncSession, dept_id: uuid.UUID
) -> DepartmentPolicy:
    """정책 행이 없으면 메모리상 default 인스턴스 반환 (저장 X).

    호출자는 부서 존재 여부를 미리 보장해야 한다.
    """
    policy = await db.get(DepartmentPolicy, dept_id)
    if policy is None:
        return make_default(dept_id)
    return policy


async def upsert_policy(
    db: AsyncSession,
    dept_id: uuid.UUID,
    actor: User,
    *,
    share_mode: DrawingShareMode | None = None,
    auto_approve_intra_team: bool | None = None,
    auto_approve_cross_team: bool | None = None,
    allow_manager_share_without_owner_consent: bool | None = None,
    allow_re_request_after_reject: bool | None = None,
    re_request_cooldown_hours: int | None = None,
    max_grant_duration_days: int | None = None,
    default_grant_duration_days: int | None = None,
) -> DepartmentPolicy:
    policy = await db.get(DepartmentPolicy, dept_id)
    created = False
    if policy is None:
        policy = _make_default(dept_id)
        created = True

    if share_mode is not None:
        policy.share_mode = share_mode
    if auto_approve_intra_team is not None:
        policy.auto_approve_intra_team = auto_approve_intra_team
    if auto_approve_cross_team is not None:
        policy.auto_approve_cross_team = auto_approve_cross_team
    if allow_manager_share_without_owner_consent is not None:
        policy.allow_manager_share_without_owner_consent = (
            allow_manager_share_without_owner_consent
        )
    if allow_re_request_after_reject is not None:
        policy.allow_re_request_after_reject = allow_re_request_after_reject
    if re_request_cooldown_hours is not None:
        policy.re_request_cooldown_hours = re_request_cooldown_hours
    if max_grant_duration_days is not None:
        policy.max_grant_duration_days = max_grant_duration_days
    if default_grant_duration_days is not None:
        policy.default_grant_duration_days = default_grant_duration_days

    policy.updated_by = actor.id

    if created:
        db.add(policy)
    await db.commit()
    await db.refresh(policy)
    return policy
