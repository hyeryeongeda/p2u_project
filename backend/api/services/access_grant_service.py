"""도면 공유(권한 부여) 비즈니스 로직 (async).

요청 생성 → 자동승인/매니저 라우팅 → 승인/거절/회수 → 목록 조회.

상태 전이는 모두 이 모듈을 통해서만 일어나야 한다 (변조 방어).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.department_policy import DepartmentPolicy
from models.drawing import Drawing
from models.drawing_access_grant import (
    ACTIVE_GRANT_STATUSES,
    DrawingAccessGrant,
    DrawingGrantScope,
    DrawingGrantStatus,
)
from models.user import User, UserRole, UserStatus
from services import (
    department_policy_service,
    drawing_service,
    permission_service,
)
from utils.exceptions import (
    ActiveGrantExists,
    ApproverNotEligible,
    GrantDurationExceeded,
    GrantNotApproved,
    GrantNotPending,
    GrantPermanentDisallowed,
    NotFound,
    ReRequestCooldown,
    ReRequestDisabled,
    ResourceForbidden,
    SelfGrantForbidden,
)


# ---------- 헬퍼 ----------
async def _get_grant_or_404(
    db: AsyncSession, grant_id: uuid.UUID
) -> DrawingAccessGrant:
    grant = await db.get(DrawingAccessGrant, grant_id)
    if grant is None:
        raise NotFound("Grant not found")
    return grant


async def _get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


def _resolve_expires_at(
    *,
    explicit_expires_at: datetime | None,
    duration_days: int | None,
    policy: DepartmentPolicy,
    now: datetime,
) -> datetime | None:
    """클라이언트 입력 + 부서 정책으로 최종 expires_at 결정.

    - 클라이언트가 expires_at 또는 duration_days 명시 → 우선
    - 둘 다 미명시 → policy.default_grant_duration_days 적용
    - 결과가 정책의 max 를 초과하면 422
    - 결과가 None(영구)인데 정책이 영구 비허용이면 422
    """
    candidate: datetime | None
    if explicit_expires_at is not None:
        candidate = explicit_expires_at
    elif duration_days is not None:
        candidate = now + timedelta(days=duration_days)
    elif policy.default_grant_duration_days is not None:
        candidate = now + timedelta(days=policy.default_grant_duration_days)
    else:
        candidate = None  # 영구

    if candidate is None:
        # 정책이 영구를 비허용하면(=max 가 설정됨 + default 도 없음) 의도적으로 차단할지
        # 결정 필요. 단순화: max 가 설정돼 있으면 영구 불가.
        if policy.max_grant_duration_days is not None and policy.default_grant_duration_days is None:
            raise GrantPermanentDisallowed()
        return None

    # 과거/지나치게 임박한 만료 차단
    if candidate <= now + timedelta(minutes=5):
        raise GrantDurationExceeded(0)

    if policy.max_grant_duration_days is not None:
        max_at = now + timedelta(days=policy.max_grant_duration_days)
        if candidate > max_at:
            raise GrantDurationExceeded(policy.max_grant_duration_days)

    return candidate


async def _check_re_request_policy(
    db: AsyncSession,
    drawing_id: uuid.UUID,
    grantee_user_id: uuid.UUID,
    policy: DepartmentPolicy,
    now: datetime,
) -> None:
    """가장 최근 REJECTED grant 가 있으면 정책 적용해 차단/허용."""
    last_rejected_at = await db.scalar(
        select(func.max(DrawingAccessGrant.rejected_at)).where(
            DrawingAccessGrant.drawing_id == drawing_id,
            DrawingAccessGrant.grantee_user_id == grantee_user_id,
            DrawingAccessGrant.status == DrawingGrantStatus.REJECTED,
        )
    )
    if last_rejected_at is None:
        return

    if not policy.allow_re_request_after_reject:
        raise ReRequestDisabled()

    cooldown = policy.re_request_cooldown_hours or 0
    if cooldown > 0:
        unlock_at = last_rejected_at + timedelta(hours=cooldown)
        if now < unlock_at:
            remaining = (unlock_at - now).total_seconds() / 3600
            raise ReRequestCooldown(remaining)


async def _has_active_grant(
    db: AsyncSession, drawing_id: uuid.UUID, grantee_user_id: uuid.UUID
) -> bool:
    stmt = select(DrawingAccessGrant.id).where(
        DrawingAccessGrant.drawing_id == drawing_id,
        DrawingAccessGrant.grantee_user_id == grantee_user_id,
        DrawingAccessGrant.status.in_(ACTIVE_GRANT_STATUSES),
    )
    return (await db.scalar(stmt)) is not None


# ---------- 요청 ----------
async def request_grant(
    db: AsyncSession,
    requester: User,
    drawing_id: uuid.UUID,
    *,
    grantee_user_id: uuid.UUID,
    explicit_expires_at: datetime | None,
    duration_days: int | None,
) -> DrawingAccessGrant:
    drawing = await drawing_service.get_drawing_or_404(db, drawing_id)

    # 요청 권한: owner 또는 admin
    if requester.role != UserRole.ADMIN and drawing.user_id != requester.id:
        raise ResourceForbidden("Only the drawing owner can request grants")

    if grantee_user_id == drawing.user_id:
        raise SelfGrantForbidden()

    grantee = await _get_user_or_404(db, grantee_user_id)
    if grantee.status != UserStatus.ACTIVE:
        raise ResourceForbidden("Grantee is not an ACTIVE user")

    if await _has_active_grant(db, drawing.id, grantee.id):
        raise ActiveGrantExists()

    # owner 부서 기준 정책 적용
    owner = await _get_user_or_404(db, drawing.user_id)
    owner_dept_id = owner.department_id
    grantee_dept_id = grantee.department_id

    policy: DepartmentPolicy
    if owner_dept_id is not None:
        policy = await department_policy_service.get_policy_or_default(
            db, owner_dept_id
        )
    else:
        # owner 부서가 없으면 default 정책으로 진행
        policy = DepartmentPolicy(
            department_id=uuid.uuid4(),
            **department_policy_service.DEFAULT_POLICY_FIELDS,
        )

    now = datetime.now(timezone.utc)

    # 거절 후 재요청 정책
    await _check_re_request_policy(db, drawing.id, grantee.id, policy, now)

    # expires_at 결정
    expires_at = _resolve_expires_at(
        explicit_expires_at=explicit_expires_at,
        duration_days=duration_days,
        policy=policy,
        now=now,
    )

    # scope 결정 + 자동 승인 판정
    is_intra = (
        owner_dept_id is not None
        and grantee_dept_id is not None
        and owner_dept_id == grantee_dept_id
    )
    lca_dept_id: uuid.UUID | None = None
    if not is_intra:
        lca_dept_id = await permission_service.get_lca_department_id(
            db, owner_dept_id, grantee_dept_id
        )

    auto_approve = False
    scope: DrawingGrantScope
    initial_status: DrawingGrantStatus
    approver_id: uuid.UUID | None = None

    if is_intra:
        scope = DrawingGrantScope.INTRA_TEAM
        # 4번: owner 본인이 자기 부서 매니저면 자동 승인
        owner_is_lead = await permission_service.is_manager_of_chain(
            db, owner.id, owner_dept_id
        ) if owner_dept_id else False
        if (
            policy.auto_approve_intra_team
            or owner_is_lead
            or requester.role == UserRole.ADMIN
        ):
            auto_approve = True
        initial_status = (
            DrawingGrantStatus.APPROVED if auto_approve
            else DrawingGrantStatus.PENDING_LEAD
        )
    else:
        # CROSS_TEAM
        scope = DrawingGrantScope.CROSS_TEAM
        # 5번: LCA 매니저가 없으면 owner 본인 책임으로 자동 승인
        lca_managers: set[uuid.UUID] = set()
        if lca_dept_id is not None:
            lca_managers = await permission_service.get_managers_of_department_chain(
                db, lca_dept_id
            )
        no_eligible_approver = lca_dept_id is None or not lca_managers

        owner_is_chief = (
            owner.id in lca_managers if lca_dept_id is not None else False
        )

        if (
            policy.auto_approve_cross_team
            or no_eligible_approver
            or owner_is_chief
            or requester.role == UserRole.ADMIN
        ):
            auto_approve = True
            scope = DrawingGrantScope.OWNER_SELF if no_eligible_approver else scope
        initial_status = (
            DrawingGrantStatus.APPROVED if auto_approve
            else DrawingGrantStatus.PENDING_CHIEF
        )

    if auto_approve:
        approver_id = requester.id

    grant = DrawingAccessGrant(
        drawing_id=drawing.id,
        grantee_user_id=grantee.id,
        requested_by=requester.id,
        approver_user_id=approver_id,
        status=initial_status,
        scope=scope,
        lca_department_id=lca_dept_id if not is_intra else None,
        expires_at=expires_at,
        approved_at=now if auto_approve else None,
    )
    db.add(grant)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        # 동시 요청으로 active grant 가 들어왔을 가능성
        if await _has_active_grant(db, drawing.id, grantee.id):
            raise ActiveGrantExists()
        raise
    await db.refresh(grant)
    return grant


# ---------- 승인/거절/회수 ----------
async def approve_grant(
    db: AsyncSession, approver: User, grant_id: uuid.UUID
) -> DrawingAccessGrant:
    grant = await _get_grant_or_404(db, grant_id)
    if grant.status not in (
        DrawingGrantStatus.PENDING_LEAD,
        DrawingGrantStatus.PENDING_CHIEF,
    ):
        raise GrantNotPending()
    if not await permission_service.can_approve_grant(db, approver, grant):
        raise ApproverNotEligible()

    grant.status = DrawingGrantStatus.APPROVED
    grant.approver_user_id = approver.id
    grant.approved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(grant)
    return grant


async def reject_grant(
    db: AsyncSession,
    approver: User,
    grant_id: uuid.UUID,
    reason: str | None = None,
) -> DrawingAccessGrant:
    grant = await _get_grant_or_404(db, grant_id)
    if grant.status not in (
        DrawingGrantStatus.PENDING_LEAD,
        DrawingGrantStatus.PENDING_CHIEF,
    ):
        raise GrantNotPending()
    if not await permission_service.can_approve_grant(db, approver, grant):
        raise ApproverNotEligible()

    grant.status = DrawingGrantStatus.REJECTED
    grant.approver_user_id = approver.id
    grant.rejected_at = datetime.now(timezone.utc)
    grant.rejection_reason = reason
    await db.commit()
    await db.refresh(grant)
    return grant


async def revoke_grant(
    db: AsyncSession, actor: User, grant_id: uuid.UUID
) -> DrawingAccessGrant:
    grant = await _get_grant_or_404(db, grant_id)
    if grant.status != DrawingGrantStatus.APPROVED:
        raise GrantNotApproved()

    drawing = await drawing_service.get_drawing_or_404(db, grant.drawing_id)
    if actor.role != UserRole.ADMIN and drawing.user_id != actor.id:
        raise ResourceForbidden("Only the drawing owner can revoke a grant")

    grant.status = DrawingGrantStatus.REVOKED
    grant.approver_user_id = actor.id
    grant.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(grant)
    return grant


# ---------- 조회 ----------
async def list_incoming(
    db: AsyncSession, user: User, *, skip: int = 0, limit: int = 20
) -> tuple[list[DrawingAccessGrant], int]:
    """내가 승인할 수 있는 PENDING grant 목록.

    - admin: 모든 PENDING_*
    - manager: 내 매니저 부서(+ 자손) 기준 PENDING_LEAD,
      그리고 lca_department_id 가 내 매니저 체인에 있는 PENDING_CHIEF
    - 그 외: 빈 목록
    """
    if user.role == UserRole.ADMIN:
        cond = DrawingAccessGrant.status.in_(
            (DrawingGrantStatus.PENDING_LEAD, DrawingGrantStatus.PENDING_CHIEF)
        )
    else:
        managed = await permission_service.get_user_managed_department_ids(
            db, user.id
        )
        if not managed:
            return [], 0
        # 매니저로서 보이는 부서들 (자손 포함) — PENDING_LEAD 매칭용
        visible_dept_ids = await permission_service.get_user_visible_department_ids(
            db, user.id
        )
        # PENDING_LEAD: drawing owner 의 부서가 visible_dept_ids 안에 있어야 함
        owners_in_visible = (
            select(User.id).where(User.department_id.in_(visible_dept_ids))
        )
        lead_cond = and_(
            DrawingAccessGrant.status == DrawingGrantStatus.PENDING_LEAD,
            DrawingAccessGrant.drawing_id.in_(
                select(Drawing.id).where(Drawing.user_id.in_(owners_in_visible))
            ),
        )
        # PENDING_CHIEF: lca 가 내 visible 안에 있는 것 (내가 그 LCA 의 ancestor 매니저인 경우 포함됨)
        chief_cond = and_(
            DrawingAccessGrant.status == DrawingGrantStatus.PENDING_CHIEF,
            DrawingAccessGrant.lca_department_id.in_(visible_dept_ids),
        )
        cond = or_(lead_cond, chief_cond)

    base = select(DrawingAccessGrant).where(cond)
    total = (
        await db.scalar(select(func.count()).select_from(base.subquery()))
    ) or 0
    rows = await db.scalars(
        base.order_by(DrawingAccessGrant.created_at.asc())
        .offset(skip)
        .limit(limit)
    )
    return list(rows), total


async def list_outgoing(
    db: AsyncSession,
    user: User,
    *,
    status: DrawingGrantStatus | None = None,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[DrawingAccessGrant], int]:
    """내가 요청자(requested_by)인 grant 목록."""
    base = select(DrawingAccessGrant).where(
        DrawingAccessGrant.requested_by == user.id
    )
    if status is not None:
        base = base.where(DrawingAccessGrant.status == status)
    total = (
        await db.scalar(select(func.count()).select_from(base.subquery()))
    ) or 0
    rows = await db.scalars(
        base.order_by(DrawingAccessGrant.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(rows), total


async def list_for_drawing(
    db: AsyncSession,
    actor: User,
    drawing_id: uuid.UUID,
    *,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[DrawingAccessGrant], int]:
    """특정 도면의 grant 목록 (owner 또는 admin)."""
    drawing = await drawing_service.get_drawing_or_404(db, drawing_id)
    if actor.role != UserRole.ADMIN and drawing.user_id != actor.id:
        raise ResourceForbidden("Only the drawing owner can view its grants")

    base = select(DrawingAccessGrant).where(
        DrawingAccessGrant.drawing_id == drawing_id
    )
    total = (
        await db.scalar(select(func.count()).select_from(base.subquery()))
    ) or 0
    rows = await db.scalars(
        base.order_by(DrawingAccessGrant.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(rows), total
