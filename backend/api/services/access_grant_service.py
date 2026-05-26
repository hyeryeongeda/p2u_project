"""도면 공유(권한 부여) 비즈니스 로직 (async).

요청 생성 → 자동승인/매니저 라우팅 → 승인/거절/회수 → 목록 조회.

상태 전이는 모두 이 모듈을 통해서만 일어나야 한다 (변조 방어).

권한 모델:
- 도면 영역에서 ADMIN 우회 분기는 모두 제거됨 (ADMIN 은 도면/grant 미관여).
- 매니저 부재(부서 체인에 매니저 0명) 시 자동 승인으로 stuck 회피.
- share_mode 가 TEAM 이면 owner 부서 ACTIVE 멤버 전원에게 일괄 grant 생성.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from models.department_policy import DepartmentPolicy, DrawingShareMode
from models.drawing import Drawing
from models.drawing_access_grant import (
    ACTIVE_GRANT_STATUSES,
    DrawingAccessGrant,
    DrawingGrantScope,
    DrawingGrantStatus,
)
from models.notification import NotificationType
from models.user import User, UserStatus
from services import (
    department_policy_service,
    drawing_service,
    notification_service,
    permission_service,
)
from utils.exceptions import (
    ActiveGrantExists,
    ApproverNotEligible,
    GrantDurationExceeded,
    GrantExpiresTooSoon,
    GrantNotApproved,
    GrantNotPending,
    GrantPermanentDisallowed,
    NotFound,
    ReRequestCooldown,
    ReRequestDisabled,
    ResourceForbidden,
    SelfGrantForbidden,
)

logger = logging.getLogger(__name__)


# ---------- 헬퍼 ----------
async def _get_grant_or_404(
    db: AsyncSession, grant_id: uuid.UUID
) -> DrawingAccessGrant:
    grant = await db.get(
        DrawingAccessGrant,
        grant_id,
        options=(
            selectinload(DrawingAccessGrant.grantee).selectinload(
                User.department
            ),
            selectinload(DrawingAccessGrant.drawing),
            selectinload(DrawingAccessGrant.requester),
        ),
    )
    if grant is None:
        raise NotFound("Grant not found")
    return grant


# ---------- 알림 페이로드/디스패치 ----------
def _build_grant_payload(
    grant: DrawingAccessGrant,
    drawing: Drawing,
    grantee: User | None,
    requester_user: User | None = None,
    approver_user: User | None = None,
) -> dict:
    """알림 시점 스냅샷 dict. JSONB 직렬화 가능하도록 UUID/enum 은 str 화.

    필드 누락이 있어도 클라가 type 으로 분기해 표시하므로 None 허용.
    """
    out: dict = {
        "grant_id": str(grant.id),
        "drawing_id": str(drawing.id) if drawing else None,
        "drawing_no": getattr(drawing, "drawing_no", None),
        "drawing_original_filename": getattr(drawing, "original_filename", None),
        "scope": grant.scope.value if grant.scope else None,
    }
    if grantee is not None:
        out["grantee_id"] = str(grantee.id)
        out["grantee_name"] = grantee.name
    else:
        out["grantee_id"] = str(grant.grantee_user_id)
        out["grantee_name"] = None
    if requester_user is not None:
        out["requester_id"] = str(requester_user.id)
        out["requester_name"] = requester_user.name
    if approver_user is not None:
        out["approver_id"] = str(approver_user.id)
        out["approver_name"] = approver_user.name
    return out


async def _notify_grant_requested(
    db: AsyncSession,
    *,
    grant: DrawingAccessGrant,
    drawing: Drawing,
    grantee: User,
    requester_user: User,
    owner_dept_id: uuid.UUID | None,
) -> None:
    """PENDING_* grant 생성 시 — 승인 권한자 매니저들에게 알림.

    PENDING_LEAD : owner 부서(+조상) 매니저 체인
    PENDING_CHIEF: grant.lca_department_id 체인
    매니저 0명이면 조용히 종료 (이미 auto-approve 분기에서 흡수됨).
    요청자 본인은 매니저여도 알림 제외.

    예외는 호출자(API)에 전파하지 않는다 — 도메인 변경은 이미 commit 됐고,
    알림 실패가 grant 응답을 500 으로 망치는 것보다 누락 로그가 낫다.
    """
    try:
        if grant.status == DrawingGrantStatus.PENDING_LEAD:
            if owner_dept_id is None:
                return
            managers = await permission_service.get_managers_of_department_chain(
                db, owner_dept_id
            )
        elif grant.status == DrawingGrantStatus.PENDING_CHIEF:
            if grant.lca_department_id is None:
                return
            managers = await permission_service.get_managers_of_department_chain(
                db, grant.lca_department_id
            )
        else:
            return

        if not managers:
            return

        payload = _build_grant_payload(
            grant, drawing, grantee, requester_user=requester_user
        )
        await notification_service.create_async(
            db,
            recipients=list(managers),
            type=NotificationType.GRANT_REQUESTED,
            payload=payload,
            exclude_user_id=requester_user.id,
        )
    except Exception:
        logger.warning(
            "grant.requested notification failed (grant_id=%s)",
            grant.id,
            exc_info=True,
        )


async def _notify_grant_approved(
    db: AsyncSession,
    *,
    grant: DrawingAccessGrant,
    drawing: Drawing,
    grantee: User,
    requester_user: User | None,
    approver_user: User,
    auto: bool,
) -> None:
    """승인 알림 — requester + grantee 에게 (approver 자기 자신은 제외).

    auto-approve 케이스: requester == approver == owner. exclude_user_id 로
    approver 를 빼면 grantee 만 남는다 (요구사항: 매니저 직접 부여 시 grantee
    한 명만). 예외는 호출자에 전파하지 않는다.
    """
    try:
        payload = _build_grant_payload(
            grant, drawing, grantee,
            requester_user=requester_user, approver_user=approver_user,
        )
        payload["auto"] = auto
        await notification_service.create_async(
            db,
            recipients=[grant.requested_by, grant.grantee_user_id],
            type=NotificationType.GRANT_APPROVED,
            payload=payload,
            exclude_user_id=approver_user.id,
        )
    except Exception:
        logger.warning(
            "grant.approved notification failed (grant_id=%s)",
            grant.id,
            exc_info=True,
        )


async def _notify_grant_rejected(
    db: AsyncSession,
    *,
    grant: DrawingAccessGrant,
    drawing: Drawing,
    grantee: User,
    requester_user: User | None,
    approver_user: User,
) -> None:
    """거절 알림 — requester + grantee + 사유. 예외 호출자에 전파 안 함."""
    try:
        payload = _build_grant_payload(
            grant, drawing, grantee,
            requester_user=requester_user, approver_user=approver_user,
        )
        payload["rejection_reason"] = grant.rejection_reason
        await notification_service.create_async(
            db,
            recipients=[grant.requested_by, grant.grantee_user_id],
            type=NotificationType.GRANT_REJECTED,
            payload=payload,
            exclude_user_id=approver_user.id,
        )
    except Exception:
        logger.warning(
            "grant.rejected notification failed (grant_id=%s)",
            grant.id,
            exc_info=True,
        )


async def _get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(
        User,
        user_id,
        options=(selectinload(User.department),),
    )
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
        raise GrantExpiresTooSoon()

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


async def _list_team_grant_targets(
    db: AsyncSession,
    *,
    drawing_id: uuid.UUID,
    owner_dept_id: uuid.UUID,
    owner_id: uuid.UUID,
    policy: DepartmentPolicy,
    now: datetime,
) -> list[User]:
    """TEAM 모드 grant 대상 사용자 선별.

    필터:
      - status == ACTIVE
      - 같은 부서 (owner_dept_id)
      - owner 본인 제외
      - 이미 active grant 보유자 제외
      - 거절 후 재요청 cooldown / disabled 정책에 걸리는 사용자 제외

    request_grant TEAM 분기와 preview 엔드포인트에서 공유.
    N+1 제거: 멤버 조회 1회 + active grant 일괄 조회 1회 + 거절 이력 일괄 조회 1회.
    """
    candidates: list[User] = list(
        await db.scalars(
            select(User)
            .options(selectinload(User.department))
            .where(
                User.status == UserStatus.ACTIVE,
                User.department_id == owner_dept_id,
                User.id != owner_id,
            )
        )
    )
    if not candidates:
        return []

    candidate_ids = [u.id for u in candidates]

    # active grant 보유자 일괄 조회
    active_grantees: set[uuid.UUID] = set(await db.scalars(
        select(DrawingAccessGrant.grantee_user_id).where(
            DrawingAccessGrant.drawing_id == drawing_id,
            DrawingAccessGrant.grantee_user_id.in_(candidate_ids),
            DrawingAccessGrant.status.in_(ACTIVE_GRANT_STATUSES),
        )
    ))

    # 거절 이력 일괄 조회 (cooldown 계산용)
    rejected_rows = await db.execute(
        select(
            DrawingAccessGrant.grantee_user_id,
            func.max(DrawingAccessGrant.rejected_at).label("last_rejected_at"),
        ).where(
            DrawingAccessGrant.drawing_id == drawing_id,
            DrawingAccessGrant.grantee_user_id.in_(candidate_ids),
            DrawingAccessGrant.status == DrawingGrantStatus.REJECTED,
        ).group_by(DrawingAccessGrant.grantee_user_id)
    )
    last_rejected: dict[uuid.UUID, datetime] = {row[0]: row[1] for row in rejected_rows}

    targets: list[User] = []
    for user in candidates:
        if user.id in active_grantees:
            continue
        rejected_at = last_rejected.get(user.id)
        if rejected_at is not None:
            if not policy.allow_re_request_after_reject:
                continue
            cooldown = policy.re_request_cooldown_hours or 0
            if cooldown > 0 and now < rejected_at + timedelta(hours=cooldown):
                continue
        targets.append(user)
    return targets


async def preview_team_grant_targets(
    db: AsyncSession,
    requester: User,
    drawing_id: uuid.UUID,
    *,
    explicit_expires_at: datetime | None = None,
    duration_days: int | None = None,
) -> tuple[list[User], DrawingShareMode]:
    """TEAM 모드 일괄 부여 미리보기. 응답: (대상 사용자 목록, 부서 share_mode).

    공유 요청 전에 owner 가 "이 도면을 팀 공유하면 누가 받을지 + 만료 정책이
    유효한지" 사전 확인용. 실제 request_grant TEAM 분기와 동일한 필터 적용.

    동작:
      - share_mode != TEAM → 빈 list + 부서 share_mode 반환 (UI 분기용 정보)
      - explicit_expires_at / duration_days 가 주어지면 _resolve_expires_at 으로
        정책 위반 사전 검증 (GrantDurationExceeded / GrantExpiresTooSoon /
        GrantPermanentDisallowed 422 raise)
      - 둘 다 None 이면 정책 default 로 동작 (실제 request 와 동일)

    호출 권한: drawing owner, 또는 정책이 매니저 우회를 허용할 때 owner 부서 매니저.
    """
    drawing = await drawing_service.get_drawing_or_404(db, drawing_id)

    owner = await _get_user_or_404(db, drawing.user_id)
    if owner.department_id is None:
        # 부서 없는 owner — share_mode default(INDIVIDUAL) 로 간주.
        # 매니저 우회도 부서 정책이 없으므로 owner 본인만 허용.
        if drawing.user_id != requester.id:
            raise ResourceForbidden(
                "Only the drawing owner can preview team grant"
            )
        return [], DrawingShareMode.INDIVIDUAL

    policy = await department_policy_service.get_policy_or_default(
        db, owner.department_id
    )

    if drawing.user_id != requester.id:
        if not (
            policy.allow_manager_share_without_owner_consent
            and await permission_service.is_manager_of_chain(
                db, requester.id, owner.department_id
            )
        ):
            raise ResourceForbidden(
                "Only the drawing owner or an owner-department manager can preview team grant"
            )

    # share_mode 가드: TEAM 이 아니면 미리보기 의미 없음 — 빈 목록 + 모드 반환
    if policy.share_mode != DrawingShareMode.TEAM:
        return [], policy.share_mode

    now = datetime.now(timezone.utc)
    # 만료 정책 사전 검증 — 위반 시 422 raise (실제 request 시와 동일)
    _resolve_expires_at(
        explicit_expires_at=explicit_expires_at,
        duration_days=duration_days,
        policy=policy,
        now=now,
    )

    targets = await _list_team_grant_targets(
        db,
        drawing_id=drawing.id,
        owner_dept_id=owner.department_id,
        owner_id=owner.id,
        policy=policy,
        now=now,
    )
    return targets, policy.share_mode


# ---------- 요청 ----------
async def _build_single_grant(
    db: AsyncSession,
    *,
    requester: User,
    drawing: Drawing,
    owner: User,
    owner_dept_id: uuid.UUID | None,
    grantee: User,
    policy: DepartmentPolicy,
    expires_at: datetime | None,
    now: datetime,
    requester_is_owner_dept_manager: bool = False,
) -> DrawingAccessGrant:
    """1명에 대한 grant 객체를 만들어 add + flush. **commit 은 호출자가**.

    팀 모드 일괄 부여에서 N명 중 일부 실패 시 전체 rollback 으로 정합성을
    보장하기 위해 트랜잭션 경계는 호출자에게 위임한다.
    flush 단계에서 partial unique index 충돌은 IntegrityError 로 propagate.

    호출자는 다음을 보장해야 한다:
      - grantee != owner (SelfGrantForbidden 사전 체크)
      - grantee.status == ACTIVE
      - 이미 active grant 가 없음 (_has_active_grant 사전 체크)
      - 거절 후 재요청 cooldown 정책 통과
    """
    grantee_dept_id = grantee.department_id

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
        # owner 본인이 자기 부서(또는 그 조상)의 매니저면 자동 승인
        owner_is_lead = await permission_service.is_manager_of_chain(
            db, owner.id, owner_dept_id
        ) if owner_dept_id else False
        # 매니저 부재 시 자동 승인 — owner 부서 체인에 매니저가 한 명도 없으면
        # 승인 라우팅 대상이 없으므로 stuck 회피용 자동 승인.
        intra_managers: set[uuid.UUID] = set()
        if owner_dept_id is not None:
            intra_managers = await permission_service.get_managers_of_department_chain(
                db, owner_dept_id
            )
        no_intra_manager = not intra_managers

        # 요청자(owner 가 아닐 수 있음)가 owner 부서 매니저면 자동 승인.
        # 매니저가 본인이 검토 후 부여한 grant 를 또 본인이 승인하는 2-step 을
        # 막기 위함 — request_grant 의 매니저 우회 분기에서 set 됨.
        requester_is_lead = (
            requester_is_owner_dept_manager
            or (requester.id in intra_managers)
        )

        if (
            policy.auto_approve_intra_team
            or owner_is_lead
            or requester_is_lead
            or no_intra_manager
        ):
            auto_approve = True
            if no_intra_manager:
                scope = DrawingGrantScope.OWNER_SELF
        initial_status = (
            DrawingGrantStatus.APPROVED if auto_approve
            else DrawingGrantStatus.PENDING_LEAD
        )
    else:
        # CROSS_TEAM
        scope = DrawingGrantScope.CROSS_TEAM
        lca_managers: set[uuid.UUID] = set()
        if lca_dept_id is not None:
            lca_managers = await permission_service.get_managers_of_department_chain(
                db, lca_dept_id
            )
        no_eligible_approver = lca_dept_id is None or not lca_managers
        owner_is_chief = (
            owner.id in lca_managers if lca_dept_id is not None else False
        )
        # 요청자 본인이 LCA 매니저인 경우도 자동 승인 (본인 승인 self-loop 방지).
        # 매니저 우회 분기(owner 부서 매니저)도 cross-team 상황에서는 LCA 체인
        # 매니저 여부에 따라 결정 — owner 부서 매니저 ≠ 반드시 LCA 매니저.
        requester_is_chief = (
            requester.id in lca_managers if lca_dept_id is not None else False
        )

        if (
            policy.auto_approve_cross_team
            or no_eligible_approver
            or owner_is_chief
            or requester_is_chief
        ):
            auto_approve = True
            if no_eligible_approver:
                scope = DrawingGrantScope.OWNER_SELF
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
    # ID 확보용 flush. partial unique index 충돌은 IntegrityError 로 호출자에 전파.
    await db.flush()
    return grant


async def request_grant(
    db: AsyncSession,
    requester: User,
    drawing_id: uuid.UUID,
    *,
    grantee_user_id: uuid.UUID | None,
    explicit_expires_at: datetime | None,
    duration_days: int | None,
) -> list[DrawingAccessGrant]:
    """공유 요청. owner 부서 정책의 share_mode 에 따라 분기.

    INDIVIDUAL : grantee_user_id 필수. 1건의 grant 반환 (list[1]).
    TEAM       : grantee_user_id 무시. owner 부서 ACTIVE 멤버 (owner 본인,
                 이미 active grant 보유자 제외) 전원에 대해 grant 생성.
                 결과 list[N]. 대상이 0명이면 빈 list.

    요청자 자격:
      - owner 본인은 항상 허용.
      - 정책 `allow_manager_share_without_owner_consent` 가 TRUE 면
        owner 부서(또는 그 조상)의 매니저도 owner 동의 없이 공유 가능.
        매니저가 요청한 grant 는 매니저 권한 안에서 발급되는 것이므로
        해당 부서/LCA 체인 매니저 자격으로 자동 승인된다.
    """
    drawing = await drawing_service.get_drawing_or_404(db, drawing_id)

    owner = await _get_user_or_404(db, drawing.user_id)
    owner_dept_id = owner.department_id

    policy: DepartmentPolicy
    if owner_dept_id is not None:
        policy = await department_policy_service.get_policy_or_default(
            db, owner_dept_id
        )
    else:
        # owner 부서가 없는 엣지 케이스 — transient default (INDIVIDUAL).
        policy = department_policy_service.make_default()

    # owner 가 아닌 요청자: 매니저 우회 정책이 켜져 있고 owner 부서 매니저인지 확인.
    is_owner = drawing.user_id == requester.id
    requester_is_owner_dept_manager = False
    if not is_owner:
        if (
            policy.allow_manager_share_without_owner_consent
            and owner_dept_id is not None
            and await permission_service.is_manager_of_chain(
                db, requester.id, owner_dept_id
            )
        ):
            requester_is_owner_dept_manager = True
        else:
            raise ResourceForbidden(
                "Only the drawing owner or an owner-department manager can request grants"
            )

    now = datetime.now(timezone.utc)
    expires_at = _resolve_expires_at(
        explicit_expires_at=explicit_expires_at,
        duration_days=duration_days,
        policy=policy,
        now=now,
    )

    if policy.share_mode == DrawingShareMode.TEAM:
        # TEAM 모드: owner 부서 ACTIVE 멤버 일괄 부여
        if owner_dept_id is None:
            return []
        targets = await _list_team_grant_targets(
            db,
            drawing_id=drawing.id,
            owner_dept_id=owner_dept_id,
            owner_id=owner.id,
            policy=policy,
            now=now,
        )
        if not targets:
            return []

        # 단일 트랜잭션: 멤버 N명 모두 add+flush 한 뒤 한 번 commit.
        # 도중에 IntegrityError(동시 grant race) 또는 다른 예외 발생 시
        # 전체 rollback — 일부만 생성되는 부분 실패 방지.
        grants: list[DrawingAccessGrant] = []
        try:
            for grantee in targets:
                grant = await _build_single_grant(
                    db,
                    requester=requester,
                    drawing=drawing,
                    owner=owner,
                    owner_dept_id=owner_dept_id,
                    grantee=grantee,
                    policy=policy,
                    expires_at=expires_at,
                    now=now,
                    requester_is_owner_dept_manager=requester_is_owner_dept_manager,
                )
                grants.append(grant)
            await db.commit()
        except IntegrityError:
            await db.rollback()
            # 사전 _has_active_grant 체크와 commit 사이에 동시 요청이 들어와
            # partial unique index 가 거부한 경우. 팀 부여는 원자성 우선이므로
            # 전체 abort.
            raise ActiveGrantExists()
        except Exception:
            await db.rollback()
            raise

        targets_by_id = {target.id: target for target in targets}
        for g in grants:
            await db.refresh(g)
            grantee = targets_by_id.get(g.grantee_user_id)
            if grantee is not None:
                set_committed_value(g, "grantee", grantee)
            set_committed_value(g, "drawing", drawing)

        # 알림: 각 grant 별로 PENDING_* 매니저 또는 auto-approve grantee.
        # commit 이후 발화이므로 publish 실패해도 grant 자체는 영속화.
        for g in grants:
            grantee = targets_by_id.get(g.grantee_user_id)
            if grantee is None:
                continue
            if g.status == DrawingGrantStatus.APPROVED:
                # TEAM auto-approve — requester == owner == approver.
                # exclude_user_id 로 requester 제외하면 grantee 만 남는다.
                await _notify_grant_approved(
                    db,
                    grant=g, drawing=drawing, grantee=grantee,
                    requester_user=requester, approver_user=requester, auto=True,
                )
            else:
                await _notify_grant_requested(
                    db,
                    grant=g, drawing=drawing, grantee=grantee,
                    requester_user=requester, owner_dept_id=owner_dept_id,
                )
        return grants

    # INDIVIDUAL 모드
    if grantee_user_id is None:
        raise ResourceForbidden(
            "grantee_user_id is required when share_mode is INDIVIDUAL"
        )
    if grantee_user_id == drawing.user_id:
        raise SelfGrantForbidden()

    grantee = await _get_user_or_404(db, grantee_user_id)
    if grantee.status != UserStatus.ACTIVE:
        raise ResourceForbidden("Grantee is not an ACTIVE user")

    if await _has_active_grant(db, drawing.id, grantee.id):
        raise ActiveGrantExists()

    await _check_re_request_policy(db, drawing.id, grantee.id, policy, now)

    try:
        grant = await _build_single_grant(
            db,
            requester=requester,
            drawing=drawing,
            owner=owner,
            owner_dept_id=owner_dept_id,
            grantee=grantee,
            policy=policy,
            expires_at=expires_at,
            now=now,
            requester_is_owner_dept_manager=requester_is_owner_dept_manager,
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        # 사전 체크 후 commit 까지의 race — 동시 요청으로 active grant 가 들어옴.
        if await _has_active_grant(db, drawing.id, grantee.id):
            raise ActiveGrantExists()
        raise
    except Exception:
        await db.rollback()
        raise

    await db.refresh(grant)
    set_committed_value(grant, "grantee", grantee)
    set_committed_value(grant, "drawing", drawing)

    # 알림: PENDING_* 면 매니저들에게, APPROVED(auto-approve) 면 grantee 에게.
    if grant.status == DrawingGrantStatus.APPROVED:
        await _notify_grant_approved(
            db,
            grant=grant, drawing=drawing, grantee=grantee,
            requester_user=requester, approver_user=requester, auto=True,
        )
    else:
        await _notify_grant_requested(
            db,
            grant=grant, drawing=drawing, grantee=grantee,
            requester_user=requester, owner_dept_id=owner_dept_id,
        )
    return [grant]


# ---------- 단건 조회 ----------
async def get_grant_for_actor(
    db: AsyncSession,
    actor: User,
    grant_id: uuid.UUID,
) -> DrawingAccessGrant:
    """grant 단건 조회. 다음 중 하나면 통과:

      - actor 가 요청자(requested_by)
      - actor 가 수신자(grantee_user_id)
      - actor 가 도면 owner
      - 매니저 승인 자격자 (PENDING_LEAD/PENDING_CHIEF 한정)

    그 외에는 ResourceForbidden. ADMIN 우회 없음 (도면/grant 영역 미관여 정책).
    """
    grant = await _get_grant_or_404(db, grant_id)
    drawing = await drawing_service.get_drawing_or_404(db, grant.drawing_id)

    if actor.id in (grant.requested_by, grant.grantee_user_id, drawing.user_id):
        return grant

    if await permission_service.can_approve_grant(db, actor, grant):
        return grant

    raise ResourceForbidden("Not authorized to view this grant")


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

    # 알림 — grantee + requester (approver 자기 자신은 제외).
    # _get_grant_or_404 가 grantee/drawing/requester 를 eager load 했으므로
    # commit 이후에도 attribute 접근 가능 (expire_on_commit=False).
    drawing = grant.drawing or await drawing_service.get_drawing_or_404(
        db, grant.drawing_id
    )
    await _notify_grant_approved(
        db,
        grant=grant, drawing=drawing, grantee=grant.grantee,
        requester_user=grant.requester, approver_user=approver, auto=False,
    )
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

    drawing = grant.drawing or await drawing_service.get_drawing_or_404(
        db, grant.drawing_id
    )
    await _notify_grant_rejected(
        db,
        grant=grant, drawing=drawing, grantee=grant.grantee,
        requester_user=grant.requester, approver_user=approver,
    )
    return grant


async def revoke_grant(
    db: AsyncSession, actor: User, grant_id: uuid.UUID
) -> DrawingAccessGrant:
    """활성 grant 를 종료 (REVOKED 상태로 전이).

    - APPROVED 회수: drawing owner 만 가능.
    - PENDING_LEAD/PENDING_CHIEF 취소: drawing owner 또는 원 요청자(requested_by) 가능.
      매니저 승인 전 요청을 거두는 동작.
    - REJECTED/REVOKED: 이미 종료 상태이므로 409 (`GRANT_NOT_APPROVED`).
    """
    grant = await _get_grant_or_404(db, grant_id)
    if grant.status not in ACTIVE_GRANT_STATUSES:
        raise GrantNotApproved()

    drawing = await drawing_service.get_drawing_or_404(db, grant.drawing_id)
    is_owner = drawing.user_id == actor.id
    is_requester = (
        grant.requested_by is not None and grant.requested_by == actor.id
    )

    if grant.status == DrawingGrantStatus.APPROVED:
        # 승인된 grant 의 회수는 owner 만.
        if not is_owner:
            raise ResourceForbidden("Only the drawing owner can revoke a grant")
    else:
        # PENDING_* 취소: owner 또는 원 요청자.
        if not (is_owner or is_requester):
            raise ResourceForbidden(
                "Only the drawing owner or the requester can cancel this grant"
            )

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

    - manager: 내 매니저 부서(+ 자손) 기준 PENDING_LEAD,
      그리고 lca_department_id 가 내 매니저 체인에 있는 PENDING_CHIEF
    - 그 외(ADMIN/ENGINEER 포함): 빈 목록.
      ADMIN 은 도면/grant 영역 미관여 정책상 제외.
    """
    managed = await permission_service.get_user_managed_department_ids(
        db, user.id
    )
    if not managed:
        return [], 0
    # 매니저로서 보이는 부서들 (자손 포함) — PENDING_LEAD 매칭용
    visible_dept_ids = await permission_service.get_user_visible_department_ids(
        db, user.id
    )
    lead_cond = and_(
        DrawingAccessGrant.status == DrawingGrantStatus.PENDING_LEAD,
        DrawingAccessGrant.drawing_id.in_(
            select(Drawing.id)
            .join(User, Drawing.user_id == User.id)
            .where(User.department_id.in_(visible_dept_ids))
        ),
    )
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
        base.options(
            selectinload(DrawingAccessGrant.grantee).selectinload(User.department),
            selectinload(DrawingAccessGrant.drawing),
            selectinload(DrawingAccessGrant.requester),
        )
        .order_by(DrawingAccessGrant.created_at.asc())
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
        base.options(
            selectinload(DrawingAccessGrant.grantee).selectinload(User.department),
            selectinload(DrawingAccessGrant.drawing),
            selectinload(DrawingAccessGrant.requester),
        )
        .order_by(DrawingAccessGrant.created_at.desc())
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
    """특정 도면의 grant 목록.

    허용: drawing owner, 또는 정책이 매니저 우회를 허용할 때 owner 부서 매니저.
    """
    drawing = await drawing_service.get_drawing_or_404(db, drawing_id)
    if drawing.user_id != actor.id:
        owner = await _get_user_or_404(db, drawing.user_id)
        allowed = False
        if owner.department_id is not None:
            policy = await department_policy_service.get_policy_or_default(
                db, owner.department_id
            )
            if (
                policy.allow_manager_share_without_owner_consent
                and await permission_service.is_manager_of_chain(
                    db, actor.id, owner.department_id
                )
            ):
                allowed = True
        if not allowed:
            raise ResourceForbidden(
                "Only the drawing owner or an owner-department manager can view its grants"
            )

    base = select(DrawingAccessGrant).where(
        DrawingAccessGrant.drawing_id == drawing_id
    )
    total = (
        await db.scalar(select(func.count()).select_from(base.subquery()))
    ) or 0
    rows = await db.scalars(
        base.options(
            selectinload(DrawingAccessGrant.grantee).selectinload(User.department),
            selectinload(DrawingAccessGrant.drawing),
            selectinload(DrawingAccessGrant.requester),
        )
        .order_by(DrawingAccessGrant.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(rows), total
