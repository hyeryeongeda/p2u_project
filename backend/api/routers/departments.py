"""Department endpoints (async).

기본 CRUD + 트리 + 매니저 매핑 + 권한 정책.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import get_current_active_user
from dependencies.permissions import require_admin
from models.user import User, UserRole
from schemas.department import (
    DepartmentCreateRequest,
    DepartmentManagerAssignRequest,
    DepartmentManagerResponse,
    DepartmentNameCheckResponse,
    DepartmentParentUpdateRequest,
    DepartmentResponse,
    DepartmentTreeNode,
    DepartmentUpdateRequest,
)
from schemas.policy import (
    DepartmentPolicyResponse,
    DepartmentPolicyUpdateRequest,
)
from schemas.user import UserSearchItem
from services import (
    department_manager_service,
    department_policy_service,
    department_service,
    permission_service,
    user_service,
)
from utils.responses import no_content, ok

router = APIRouter()


def _to_data(dept) -> dict:
    return DepartmentResponse.model_validate(dept).model_dump(mode="json")


# ---------- 기본 CRUD ----------
@router.get("", summary="부서 목록")
async def list_departments(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    items, total = await department_service.list_departments(
        db, skip=skip, limit=limit
    )
    return ok(
        {
            "items": [_to_data(d) for d in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/tree", summary="부서 트리 (계층 구조)")
async def department_tree(
    db: AsyncSession = Depends(get_db),
):
    rows = await department_service.list_all_for_tree(db)
    by_id: dict[uuid.UUID, DepartmentTreeNode] = {
        d.id: DepartmentTreeNode(
            id=d.id, name=d.name, parent_id=d.parent_id, children=[]
        )
        for d in rows
    }
    roots: list[DepartmentTreeNode] = []
    for d in rows:
        node = by_id[d.id]
        parent = by_id.get(d.parent_id) if d.parent_id else None
        if parent is None:
            roots.append(node)
        else:
            parent.children.append(node)
    return ok(
        {"items": [n.model_dump(mode="json") for n in roots], "total": len(rows)}
    )


@router.get("/check/name", summary="부서명 중복 확인")
async def check_department_name(
    name: str = Query(..., min_length=1, max_length=100),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    taken = await department_service.is_name_taken(db, name.strip())
    return ok(
        DepartmentNameCheckResponse(
            name=name.strip(), available=not taken
        ).model_dump()
    )


@router.get("/{dept_id}", summary="부서 단건 조회")
async def get_department(
    dept_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    dept = await department_service.get_department(db, dept_id)
    return ok(_to_data(dept))


@router.post("", summary="부서 생성 (admin)", status_code=status.HTTP_201_CREATED)
async def create_department(
    payload: DepartmentCreateRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    dept = await department_service.create_department(
        db, name=payload.name, parent_id=payload.parent_id
    )
    return ok(
        _to_data(dept),
        message="Department created",
        status_code=status.HTTP_201_CREATED,
    )


@router.patch("/{dept_id}", summary="부서 수정 (admin)")
async def update_department(
    dept_id: uuid.UUID,
    payload: DepartmentUpdateRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    dept = await department_service.update_department(
        db, dept_id, name=payload.name
    )
    return ok(_to_data(dept), message="Department updated")


@router.patch("/{dept_id}/parent", summary="부서 부모 변경 (admin)")
async def update_parent(
    dept_id: uuid.UUID,
    payload: DepartmentParentUpdateRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    dept = await department_service.update_parent(
        db, dept_id, payload.parent_id
    )
    return ok(_to_data(dept), message="Department parent updated")


@router.delete("/{dept_id}", summary="부서 삭제 (admin)")
async def delete_department(
    dept_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    await department_service.delete_department(db, dept_id)
    return no_content()


# ---------- 부서 매니저(부서장) ----------
def _to_manager_data(link) -> dict:
    return DepartmentManagerResponse.model_validate(link).model_dump(mode="json")


@router.get("/{dept_id}/managers", summary="부서장 목록")
async def list_managers(
    dept_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_active_user),
):
    await department_service.ensure_exists(db, dept_id)
    items = await department_manager_service.list_managers(db, dept_id)
    return ok({"items": [_to_manager_data(m) for m in items], "total": len(items)})


@router.post(
    "/{dept_id}/managers",
    summary="부서장 지정 (admin)",
    status_code=status.HTTP_201_CREATED,
)
async def assign_manager(
    dept_id: uuid.UUID,
    payload: DepartmentManagerAssignRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    await department_service.ensure_exists(db, dept_id)
    link = await department_manager_service.assign_manager(
        db, dept_id, payload.user_id, admin
    )
    return ok(
        _to_manager_data(link),
        message="Manager assigned",
        status_code=status.HTTP_201_CREATED,
    )


@router.delete(
    "/{dept_id}/managers/{user_id}",
    summary="부서장 해제 (admin)",
)
async def remove_manager(
    dept_id: uuid.UUID,
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    await department_service.ensure_exists(db, dept_id)
    await department_manager_service.remove_manager(db, dept_id, user_id)
    return no_content()


# ---------- 부서 멤버 ----------
@router.get("/{dept_id}/members", summary="부서 멤버 목록")
async def list_department_members(
    dept_id: uuid.UUID,
    role: UserRole | None = Query(
        None, description="역할 필터 (admin/manager/engineer)"
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """부서 ACTIVE 멤버 목록.

    이메일 노출 정책은 /users/search 와 동일 (하이브리드):
      - caller 와 같은 본부면 평문, 외부 본부면 마스킹.
      - admin 은 항상 평문.

    role 쿼리 파라미터 지정 시 해당 역할만 필터링.
    """
    await department_service.ensure_exists(db, dept_id)
    items, total = await user_service.list_department_members(
        db,
        department_id=dept_id,
        exclude_user_id=current_user.id,
        role=role,
        skip=skip,
        limit=limit,
    )

    division_dept_ids = await user_service.get_caller_division_department_ids(
        db, current_user
    )

    rendered = []
    for u in items:
        same_division = division_dept_ids is None or (
            u.department_id is not None and u.department_id in division_dept_ids
        )
        login_id = (
            u.login_id if same_division else user_service.mask_email(u.login_id)
        )
        rendered.append(
            UserSearchItem(
                id=u.id,
                login_id=login_id,
                login_id_masked=not same_division,
                name=u.name,
                role=u.role,
                department=None,  # 부서별 조회라 dept 필드 중복 — 생략
            ).model_dump(mode="json")
        )
    return ok(
        {
            "items": rendered,
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


# ---------- 부서 권한 정책 ----------
def _to_policy_data(policy) -> dict:
    return DepartmentPolicyResponse.model_validate(policy).model_dump(mode="json")


async def _ensure_can_edit_policy(
    db: AsyncSession, user: User, dept_id: uuid.UUID
) -> None:
    """admin 또는 해당 부서(또는 그 조상)의 매니저만 정책 수정 가능."""
    if user.role == UserRole.ADMIN:
        return
    if user.role == UserRole.MANAGER:
        if await permission_service.is_manager_of_chain(db, user.id, dept_id):
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only admin or managers of this department can edit policy",
    )


@router.get("/{dept_id}/policy", summary="부서 권한 정책 조회")
async def get_policy(
    dept_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_active_user),
):
    await department_service.ensure_exists(db, dept_id)
    policy = await department_policy_service.get_policy_or_default(db, dept_id)
    return ok(_to_policy_data(policy))


@router.put(
    "/{dept_id}/policy",
    summary="부서 권한 정책 수정 (admin 또는 매니저)",
)
async def update_policy(
    dept_id: uuid.UUID,
    payload: DepartmentPolicyUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    await department_service.ensure_exists(db, dept_id)
    await _ensure_can_edit_policy(db, current_user, dept_id)
    policy = await department_policy_service.upsert_policy(
        db,
        dept_id,
        current_user,
        share_mode=payload.share_mode,
        auto_approve_intra_team=payload.auto_approve_intra_team,
        auto_approve_cross_team=payload.auto_approve_cross_team,
        allow_manager_share_without_owner_consent=(
            payload.allow_manager_share_without_owner_consent
        ),
        allow_re_request_after_reject=payload.allow_re_request_after_reject,
        re_request_cooldown_hours=payload.re_request_cooldown_hours,
        max_grant_duration_days=payload.max_grant_duration_days,
        default_grant_duration_days=payload.default_grant_duration_days,
    )
    return ok(_to_policy_data(policy), message="Department policy updated")
