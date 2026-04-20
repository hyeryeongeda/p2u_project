from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import get_current_user
from dependencies.permissions import require_admin, require_manager
from models.user import User
from schemas.item import ItemCreate, ItemUpdate, ItemResponse
from services.item_service import ItemService

router = APIRouter(prefix="/api/v1/items", tags=["Items"])


@router.post("", response_model=ItemResponse, status_code=201)
async def create_item(
    data: ItemCreate,
    user: User = Depends(require_manager),
    db: AsyncSession = Depends(get_db),
):
    """아이템 생성 — ADMIN, MANAGER만 가능"""
    service = ItemService(db)
    return await service.create(data, created_by=user.id)


@router.get("", response_model=List[ItemResponse])
async def list_items(
    status: Optional[str] = Query(None, description="상태 필터"),
    category: Optional[str] = Query(None, description="카테고리 필터"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """아이템 목록 — 모든 인증된 사용자"""
    service = ItemService(db)
    return await service.get_list(
        status=status, category=category, skip=skip, limit=limit
    )


@router.get("/{item_id}", response_model=ItemResponse)
async def get_item(
    item_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """아이템 상세 조회"""
    service = ItemService(db)
    item = await service.get_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.put("/{item_id}", response_model=ItemResponse)
async def update_item(
    item_id: UUID,
    data: ItemUpdate,
    user: User = Depends(require_manager),
    db: AsyncSession = Depends(get_db),
):
    """아이템 수정 — ADMIN, MANAGER만 가능"""
    service = ItemService(db)
    return await service.update(item_id, data, updated_by=user.id)


@router.delete("/{item_id}", status_code=204)
async def delete_item(
    item_id: UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """아이템 삭제 — ADMIN만 가능"""
    service = ItemService(db)
    await service.delete(item_id, deleted_by=user.id)
