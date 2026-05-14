"""도면 권한 grant 엔드포인트 (async).

- GET    /grants/incoming           : 내가 승인할 PENDING 목록 (admin/manager)
- GET    /grants/outgoing           : 내가 요청한 grant 목록
- PATCH  /grants/{grant_id}/approve
- PATCH  /grants/{grant_id}/reject
- DELETE /grants/{grant_id}         : 회수/취소
                                       APPROVED → owner 회수, PENDING_* → owner/요청자 취소

도면 단위 조작(요청 생성/도면별 목록)은 routers/drawings.py 에 위치.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import get_current_active_user
from models.drawing_access_grant import DrawingGrantStatus
from models.user import User
from schemas.grant import GrantListItem, GrantRejectRequest, GrantResponse
from services import access_grant_service
from utils.responses import no_content, ok

router = APIRouter()


def _to_response(grant) -> dict:
    return GrantResponse.model_validate(grant).model_dump(mode="json")


def _to_list_item(grant) -> dict:
    return GrantListItem.model_validate(grant).model_dump(mode="json")


@router.get("/incoming", summary="내가 승인할 수 있는 PENDING grant")
async def list_incoming(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await access_grant_service.list_incoming(
        db, current_user, skip=skip, limit=limit
    )
    return ok(
        {
            "items": [_to_list_item(g) for g in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/outgoing", summary="내가 요청한 grant 목록")
async def list_outgoing(
    status: DrawingGrantStatus | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await access_grant_service.list_outgoing(
        db, current_user, status=status, skip=skip, limit=limit
    )
    return ok(
        {
            "items": [_to_list_item(g) for g in items],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/{grant_id}", summary="grant 단건 조회")
async def get_grant(
    grant_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """grant 상세. 관여 당사자(요청자/수신자/도면 owner) 또는 PENDING 승인 자격자만."""
    grant = await access_grant_service.get_grant_for_actor(
        db, current_user, grant_id
    )
    return ok(_to_response(grant))


@router.patch("/{grant_id}/approve", summary="grant 승인")
async def approve(
    grant_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    grant = await access_grant_service.approve_grant(db, current_user, grant_id)
    return ok(_to_response(grant), message="Grant approved")


@router.patch("/{grant_id}/reject", summary="grant 거절")
async def reject(
    grant_id: uuid.UUID,
    payload: GrantRejectRequest | None = None,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    reason = payload.reason if payload else None
    grant = await access_grant_service.reject_grant(
        db, current_user, grant_id, reason=reason
    )
    return ok(_to_response(grant), message="Grant rejected")


@router.delete("/{grant_id}", summary="grant 회수/취소")
async def revoke(
    grant_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """활성 grant 종료.

    - APPROVED 회수: drawing owner 만.
    - PENDING_LEAD/PENDING_CHIEF 취소: drawing owner 또는 원 요청자.
    - 이미 종료(REJECTED/REVOKED): 409 (`GRANT_NOT_APPROVED`).
    """
    await access_grant_service.revoke_grant(db, current_user, grant_id)
    return no_content()
