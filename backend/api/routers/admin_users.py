"""Admin user management endpoints."""
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from database import get_db
from dependencies.permissions import require_admin
from models.user import User, UserStatus
from schemas.user import AdminUserResponse, RejectRequest
from services import admin_service
from utils.responses import ok

router = APIRouter()


def _to_admin_data(user: User) -> dict:
    return AdminUserResponse.model_validate(user).model_dump(mode="json")


@router.get("/users/pending", summary="가입 대기 목록")
def list_pending(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    items, total = admin_service.list_pending(db, skip=skip, limit=limit)
    return ok(
        {
            "items": [_to_admin_data(u) for u in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/users", summary="전체 사용자 목록")
def list_users(
    status: UserStatus | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    items, total = admin_service.list_users(db, status=status, skip=skip, limit=limit)
    return ok(
        {
            "items": [_to_admin_data(u) for u in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/users/{user_id}", summary="사용자 상세")
def get_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    user = admin_service.get_user(db, user_id)
    return ok(_to_admin_data(user))


@router.patch("/users/{user_id}/approve", summary="가입 승인")
def approve(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = admin_service.approve_user(db, user_id, admin)
    return ok(_to_admin_data(user), message="User approved")


@router.patch("/users/{user_id}/reject", summary="가입 거절")
def reject(
    user_id: uuid.UUID,
    payload: RejectRequest | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    reason = payload.reason if payload else None
    user = admin_service.reject_user(db, user_id, admin, reason=reason)
    return ok(_to_admin_data(user), message="User rejected")
