"""권한·가시성 판정 (async).

핵심 책임:
- 부서 트리 조작 (조상/자손 ID 집합, LCA)
- 매니저 권한 판정 (어떤 부서의 매니저인지, 어떤 부서들이 보이는지)
- 도면 가시성 판정 (단건 + SQL filter 합성)
- 활성 grant 존재 판정

여기에서 모든 권한 결정을 일원화한다. 라우터/서비스에서 ad-hoc 검사 금지.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from models.department import Department
from models.department_manager import DepartmentManager
from models.drawing import Drawing
from models.drawing_access_grant import (
    DrawingAccessGrant,
    DrawingGrantStatus,
)
from models.user import User, UserRole


# ---------- 부서 트리 ----------
async def get_descendant_department_ids(
    db: AsyncSession, dept_id: uuid.UUID, *, include_self: bool = True
) -> set[uuid.UUID]:
    """주어진 부서 + 모든 자손(재귀) ID 집합."""
    cte = (
        select(Department.id.label("id"))
        .where(Department.id == dept_id)
        .cte("descendants", recursive=True)
    )
    cte = cte.union_all(
        select(Department.id).where(Department.parent_id == cte.c.id)
    )
    rows = await db.scalars(select(cte.c.id))
    ids = set(rows)
    if not include_self:
        ids.discard(dept_id)
    return ids


async def get_ancestor_chain(
    db: AsyncSession, dept_id: uuid.UUID
) -> list[uuid.UUID]:
    """dept_id 부터 root 까지 순서대로의 ID 리스트.

    재귀 CTE 한 쿼리로 처리 — 루프별 쿼리(N번) 제거.
    depth 기준 정렬로 LCA 계산에서 child→root 순서를 보장.
    """
    from sqlalchemy import literal

    anchor = (
        select(
            Department.id.label("id"),
            Department.parent_id.label("parent_id"),
            literal(0).label("depth"),
        )
        .where(Department.id == dept_id)
        .cte("ancestors", recursive=True)
    )
    recursive_part = select(
        Department.id,
        Department.parent_id,
        (anchor.c.depth + 1).label("depth"),
    ).where(Department.id == anchor.c.parent_id)

    ancestors = anchor.union_all(recursive_part)
    rows = await db.execute(select(ancestors.c.id).order_by(ancestors.c.depth))
    return [row[0] for row in rows]


async def get_ancestor_department_ids(
    db: AsyncSession, dept_id: uuid.UUID, *, include_self: bool = True
) -> set[uuid.UUID]:
    chain = await get_ancestor_chain(db, dept_id)
    ids = set(chain)
    if not include_self:
        ids.discard(dept_id)
    return ids


async def get_lca_department_id(
    db: AsyncSession,
    a_dept: uuid.UUID | None,
    b_dept: uuid.UUID | None,
) -> uuid.UUID | None:
    """두 부서의 최소 공통 조상. 없으면 None (한쪽이 NULL 이거나 트리 분리)."""
    if a_dept is None or b_dept is None:
        return None
    if a_dept == b_dept:
        return a_dept
    chain_a = await get_ancestor_chain(db, a_dept)
    chain_b_set = set(await get_ancestor_chain(db, b_dept))
    for d in chain_a:
        if d in chain_b_set:
            return d
    return None


# ---------- 매니저 권한 ----------
async def get_user_managed_department_ids(
    db: AsyncSession, user_id: uuid.UUID
) -> set[uuid.UUID]:
    """user 가 명시적으로 매니저로 등록된 부서들."""
    rows = await db.scalars(
        select(DepartmentManager.department_id).where(
            DepartmentManager.user_id == user_id
        )
    )
    return set(rows)


async def get_user_visible_department_ids(
    db: AsyncSession, user_id: uuid.UUID
) -> set[uuid.UUID]:
    """매니저 부서 + 그 자손 부서들 ID. 매니저 권한 가시 범위."""
    managed = await get_user_managed_department_ids(db, user_id)
    if not managed:
        return set()
    base = (
        select(Department.id.label("id"))
        .where(Department.id.in_(managed))
        .cte("vis", recursive=True)
    )
    base = base.union_all(
        select(Department.id).where(Department.parent_id == base.c.id)
    )
    rows = await db.scalars(select(base.c.id))
    return set(rows)


async def get_managers_of_department_chain(
    db: AsyncSession, dept_id: uuid.UUID
) -> set[uuid.UUID]:
    """dept_id 와 그 조상 부서들 어디든 매니저로 등록된 user 들."""
    ancestors = await get_ancestor_department_ids(db, dept_id)
    if not ancestors:
        return set()
    rows = await db.scalars(
        select(DepartmentManager.user_id).where(
            DepartmentManager.department_id.in_(ancestors)
        )
    )
    return set(rows)


async def is_manager_of_chain(
    db: AsyncSession, user_id: uuid.UUID, dept_id: uuid.UUID
) -> bool:
    """user 가 dept_id 또는 그 조상 부서의 매니저인지.

    예: 사장(루트 부서 매니저) 은 모든 자식 부서의 도면을 본다.
    """
    ancestors = await get_ancestor_department_ids(db, dept_id)
    if not ancestors:
        return False
    managed = await get_user_managed_department_ids(db, user_id)
    return bool(ancestors & managed)


# ---------- Active grant ----------
async def has_active_grant(
    db: AsyncSession, user_id: uuid.UUID, drawing_id: uuid.UUID
) -> bool:
    now = datetime.now(timezone.utc)
    stmt = select(DrawingAccessGrant.id).where(
        DrawingAccessGrant.drawing_id == drawing_id,
        DrawingAccessGrant.grantee_user_id == user_id,
        DrawingAccessGrant.status == DrawingGrantStatus.APPROVED,
        or_(
            DrawingAccessGrant.expires_at.is_(None),
            DrawingAccessGrant.expires_at > now,
        ),
    )
    return (await db.scalar(stmt)) is not None


# ---------- 도면 가시성 ----------
async def can_view_drawing(
    db: AsyncSession, user: User, drawing: Drawing
) -> bool:
    """단건 도면에 대한 가시성. 라우터에서 가드로 사용.

    조건 (OR):
      1) admin
      2) drawing.user_id == user.id
      3) user 가 drawing owner 의 부서(또는 그 조상) 의 매니저
      4) APPROVED 상태의 만료되지 않은 grant 가 있음
    """
    if user.role == UserRole.ADMIN:
        return True
    if drawing.user_id == user.id:
        return True

    # 매니저 권한: owner 의 부서가 user 가 관리하는 부서들의 자손인가
    visible = await get_user_visible_department_ids(db, user.id)
    if visible:
        owner_dept = await db.scalar(
            select(User.department_id).where(User.id == drawing.user_id)
        )
        if owner_dept is not None and owner_dept in visible:
            return True

    return await has_active_grant(db, user.id, drawing.id)


async def visible_drawing_filter(
    db: AsyncSession, user: User
) -> ColumnElement | None:
    """SQL WHERE 절에 합성할 가시성 조건. None 이면 필터 안 함(=admin)."""
    if user.role == UserRole.ADMIN:
        return None

    own_cond = Drawing.user_id == user.id

    visible_dept_ids = await get_user_visible_department_ids(db, user.id)
    owner_in_visible_cond: ColumnElement | None = None
    if visible_dept_ids:
        owner_in_visible_cond = Drawing.user_id.in_(
            select(User.id).where(User.department_id.in_(visible_dept_ids))
        )

    now = datetime.now(timezone.utc)
    grant_cond = exists(
        select(DrawingAccessGrant.id).where(
            DrawingAccessGrant.drawing_id == Drawing.id,
            DrawingAccessGrant.grantee_user_id == user.id,
            DrawingAccessGrant.status == DrawingGrantStatus.APPROVED,
            or_(
                DrawingAccessGrant.expires_at.is_(None),
                DrawingAccessGrant.expires_at > now,
            ),
        )
    )

    conds = [own_cond, grant_cond]
    if owner_in_visible_cond is not None:
        conds.append(owner_in_visible_cond)
    return or_(*conds)


# ---------- Grant 승인자 자격 ----------
async def can_approve_grant(
    db: AsyncSession, user: User, grant: DrawingAccessGrant
) -> bool:
    """approve/reject 자격.

    - PENDING_LEAD: owner 부서의 매니저 (자기 부서 또는 그 조상)
    - PENDING_CHIEF: grant.lca_department_id 의 매니저 (자기 또는 그 조상)

    ADMIN 우회 분기는 제거됨 (ADMIN 은 도면/grant 영역 미관여 정책).
    """
    if grant.status not in (
        DrawingGrantStatus.PENDING_LEAD,
        DrawingGrantStatus.PENDING_CHIEF,
    ):
        return False

    if grant.status == DrawingGrantStatus.PENDING_LEAD:
        owner_dept = await db.scalar(
            select(User.department_id)
            .join(Drawing, Drawing.user_id == User.id)
            .where(Drawing.id == grant.drawing_id)
        )
        if owner_dept is None:
            return False
        return await is_manager_of_chain(db, user.id, owner_dept)

    # PENDING_CHIEF
    lca = grant.lca_department_id
    if lca is None:
        return False
    return await is_manager_of_chain(db, user.id, lca)
