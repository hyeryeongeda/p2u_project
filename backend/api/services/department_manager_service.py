"""부서 매니저(부서장) 매핑 관리 (async)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.department_manager import DepartmentManager
from models.user import User, UserRole, UserStatus
from utils.exceptions import (
    ManagerAlreadyAssigned,
    ManagerNotAssigned,
    ManagerTargetInactive,
    NotFound,
)


async def list_managers(
    db: AsyncSession, dept_id: uuid.UUID
) -> list[DepartmentManager]:
    rows = await db.scalars(
        select(DepartmentManager).where(DepartmentManager.department_id == dept_id)
    )
    return list(rows)


async def list_user_departments(
    db: AsyncSession, user_id: uuid.UUID
) -> list[DepartmentManager]:
    rows = await db.scalars(
        select(DepartmentManager).where(DepartmentManager.user_id == user_id)
    )
    return list(rows)


async def assign_manager(
    db: AsyncSession,
    dept_id: uuid.UUID,
    user_id: uuid.UUID,
    admin: User,
) -> DepartmentManager:
    """부서장 지정. ENGINEER 였으면 MANAGER 로 자동 승격."""
    target = await db.get(User, user_id)
    if target is None:
        raise NotFound("User not found")
    if target.status != UserStatus.ACTIVE:
        raise ManagerTargetInactive()

    existing = await db.scalar(
        select(DepartmentManager).where(
            DepartmentManager.department_id == dept_id,
            DepartmentManager.user_id == user_id,
        )
    )
    if existing is not None:
        raise ManagerAlreadyAssigned()

    if target.role == UserRole.ENGINEER:
        target.role = UserRole.MANAGER

    link = DepartmentManager(
        department_id=dept_id,
        user_id=user_id,
        assigned_by=admin.id,
    )
    db.add(link)
    try:
        await db.commit()
    except IntegrityError:
        # 동시 호출 race: 두 admin 이 같은 (dept, user) 를 거의 동시에 등록
        await db.rollback()
        raise ManagerAlreadyAssigned()
    await db.refresh(link)
    return link


async def remove_manager(
    db: AsyncSession, dept_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    """부서장 해제. 더 이상 어떤 부서의 매니저도 아니면 ENGINEER 로 강등 (admin 보존)."""
    link = await db.scalar(
        select(DepartmentManager).where(
            DepartmentManager.department_id == dept_id,
            DepartmentManager.user_id == user_id,
        )
    )
    if link is None:
        raise ManagerNotAssigned()
    await db.delete(link)
    await db.flush()

    target = await db.get(User, user_id)
    if target is not None and target.role == UserRole.MANAGER:
        remaining = await db.scalar(
            select(DepartmentManager.user_id)
            .where(DepartmentManager.user_id == user_id)
            .limit(1)
        )
        if remaining is None:
            target.role = UserRole.ENGINEER

    await db.commit()
