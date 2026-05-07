"""Admin user management endpoints (async)."""
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.permissions import require_admin
from models.user import User, UserRole, UserStatus
from schemas.user import (
    AdminPasswordResetResponse,
    AdminUserDeleteRequest,
    AdminUserResponse,
    AdminUserUpdateRequest,
    RejectRequest,
)
from services import admin_service
from utils.responses import no_content, ok

router = APIRouter()


def _to_admin_data(user: User) -> dict:
    return AdminUserResponse.model_validate(user).model_dump(mode="json")


@router.get("/users/pending", summary="가입 대기 목록")
async def list_pending(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    items, total = await admin_service.list_pending(db, skip=skip, limit=limit)
    return ok(
        {
            "items": [_to_admin_data(u) for u in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/users", summary="전체 사용자 목록")
async def list_users(
    status: UserStatus | None = None,
    department_id: uuid.UUID | None = None,
    role: UserRole | None = None,
    q: str | None = Query(None, min_length=1, max_length=100),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    items, total = await admin_service.list_users(
        db,
        status=status,
        department_id=department_id,
        role=role,
        q=q,
        skip=skip,
        limit=limit,
    )
    return ok(
        {
            "items": [_to_admin_data(u) for u in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/users/{user_id}", summary="사용자 상세")
async def get_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    user = await admin_service.get_user(db, user_id)
    return ok(_to_admin_data(user))


@router.patch("/users/{user_id}", summary="사용자 정보 수정 (이름/부서/역할)")
async def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = await admin_service.update_user(
        db,
        user_id,
        admin,
        name=payload.name,
        department_id=payload.department_id,
        role=payload.role,
    )
    return ok(_to_admin_data(user), message="User updated")


@router.patch("/users/{user_id}/approve", summary="가입 승인")
async def approve(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = await admin_service.approve_user(db, user_id, admin)
    return ok(_to_admin_data(user), message="User approved")


@router.patch("/users/{user_id}/reject", summary="가입 거절")
async def reject(
    user_id: uuid.UUID,
    payload: RejectRequest | None = None,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    reason = payload.reason if payload else None
    user = await admin_service.reject_user(db, user_id, admin, reason=reason)
    return ok(_to_admin_data(user), message="User rejected")


@router.post(
    "/users/{user_id}/password-reset",
    summary="임시 비밀번호 발급 (admin) — 평문 비번을 응답으로 단 한 번 반환",
)
async def reset_password(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user, temp_password = await admin_service.reset_password(db, user_id, admin)
    data = AdminPasswordResetResponse(
        user_id=user.id,
        login_id=user.login_id,
        temp_password=temp_password,
        must_change_password=user.must_change_password,
        expires_at=user.temp_password_expires_at,
    ).model_dump(mode="json")
    return ok(data, message="Temporary password issued")


@router.delete("/users", summary="사용자 삭제 (대상 role != admin)")
async def delete_user(
    payload: AdminUserDeleteRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    await admin_service.delete_user(db, payload.user_id, admin)
    return no_content()
