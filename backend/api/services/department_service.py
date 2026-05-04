"""Department 비즈니스 로직 (async)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.department import Department
from models.user import User, UserStatus
from utils.exceptions import (
    DepartmentCodeAlreadyExists,
    DepartmentCycleDetected,
    DepartmentHasUsers,
    DepartmentNameAlreadyExists,
    DepartmentParentSameAsSelf,
    NotFound,
)


# ---------- 헬퍼 ----------
async def _get_or_404(db: AsyncSession, dept_id: uuid.UUID) -> Department:
    dept = await db.get(Department, dept_id)
    if dept is None:
        raise NotFound("Department not found")
    return dept


async def is_name_taken(
    db: AsyncSession, name: str, *, exclude_id: uuid.UUID | None = None
) -> bool:
    stmt = select(Department.id).where(Department.name == name)
    if exclude_id is not None:
        stmt = stmt.where(Department.id != exclude_id)
    return (await db.scalar(stmt)) is not None


async def is_code_taken(
    db: AsyncSession, code: str, *, exclude_id: uuid.UUID | None = None
) -> bool:
    stmt = select(Department.id).where(Department.code == code)
    if exclude_id is not None:
        stmt = stmt.where(Department.id != exclude_id)
    return (await db.scalar(stmt)) is not None


async def _would_create_cycle(
    db: AsyncSession, dept_id: uuid.UUID, new_parent_id: uuid.UUID
) -> bool:
    """new_parent_id 가 dept_id 의 자손이면 사이클."""
    if dept_id == new_parent_id:
        return True
    # new_parent_id 의 ancestor 체인에 dept_id 가 있으면 사이클
    visited: set[uuid.UUID] = set()
    cur: uuid.UUID | None = new_parent_id
    while cur is not None and cur not in visited:
        visited.add(cur)
        if cur == dept_id:
            return True
        cur = await db.scalar(
            select(Department.parent_id).where(Department.id == cur)
        )
    return False


# ---------- 조회 ----------
async def list_departments(
    db: AsyncSession, *, skip: int = 0, limit: int = 100
) -> tuple[list[Department], int]:
    base = select(Department)
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.order_by(Department.name.asc()).offset(skip).limit(limit)
    )
    return list(result), total


async def get_department(db: AsyncSession, dept_id: uuid.UUID) -> Department:
    return await _get_or_404(db, dept_id)


async def list_all_for_tree(db: AsyncSession) -> list[Department]:
    """트리 빌드용 — 모든 부서 한 번에. 부서 수가 수천 미만이라 OK."""
    rows = await db.scalars(
        select(Department).order_by(Department.name.asc())
    )
    return list(rows)


# ---------- 생성/수정/삭제 ----------
async def create_department(
    db: AsyncSession,
    *,
    name: str,
    code: str | None,
    parent_id: uuid.UUID | None = None,
) -> Department:
    if await is_name_taken(db, name):
        raise DepartmentNameAlreadyExists(name)
    if code and await is_code_taken(db, code):
        raise DepartmentCodeAlreadyExists(code)
    if parent_id is not None:
        await _get_or_404(db, parent_id)

    dept = Department(name=name, code=code, parent_id=parent_id)
    db.add(dept)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        if await is_name_taken(db, name):
            raise DepartmentNameAlreadyExists(name)
        if code and await is_code_taken(db, code):
            raise DepartmentCodeAlreadyExists(code)
        raise
    await db.refresh(dept)
    return dept


async def update_department(
    db: AsyncSession,
    dept_id: uuid.UUID,
    *,
    name: str | None,
    code: str | None,
) -> Department:
    dept = await _get_or_404(db, dept_id)
    if name is not None and name != dept.name:
        if await is_name_taken(db, name, exclude_id=dept_id):
            raise DepartmentNameAlreadyExists(name)
        dept.name = name
    if code is not None:
        normalized = code or None
        if normalized and normalized != dept.code:
            if await is_code_taken(db, normalized, exclude_id=dept_id):
                raise DepartmentCodeAlreadyExists(normalized)
        dept.code = normalized
    await db.commit()
    await db.refresh(dept)
    return dept


async def update_parent(
    db: AsyncSession, dept_id: uuid.UUID, new_parent_id: uuid.UUID | None
) -> Department:
    """부모 부서 변경. NULL 이면 루트로 변경. 사이클은 거부."""
    dept = await _get_or_404(db, dept_id)
    if new_parent_id is not None:
        if new_parent_id == dept_id:
            raise DepartmentParentSameAsSelf()
        await _get_or_404(db, new_parent_id)
        if await _would_create_cycle(db, dept_id, new_parent_id):
            raise DepartmentCycleDetected()
    dept.parent_id = new_parent_id
    await db.commit()
    await db.refresh(dept)
    return dept


async def delete_department(db: AsyncSession, dept_id: uuid.UUID) -> None:
    """부서 삭제. 활성 사용자(PENDING/ACTIVE)가 남아있으면 거부."""
    dept = await _get_or_404(db, dept_id)

    active_count = (
        await db.scalar(
            select(func.count(User.id)).where(
                User.department_id == dept_id,
                User.status.in_([UserStatus.PENDING, UserStatus.ACTIVE]),
            )
        )
        or 0
    )
    if active_count > 0:
        raise DepartmentHasUsers(active_count)

    await db.delete(dept)
    await db.commit()


# ---------- 회원가입에서 사용: 존재 검증 ----------
async def ensure_exists(db: AsyncSession, dept_id: uuid.UUID) -> Department:
    return await _get_or_404(db, dept_id)
