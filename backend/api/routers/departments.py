"""Department endpoints (async).

GET    /departments              - 목록 조회 (회원가입 폼/사용자 모두 접근)
GET    /departments/{id}         - 단건 조회
GET    /departments/check/name   - 부서명 중복 체크 (admin 전용 — 부서 생성 폼)
POST   /departments              - 부서 생성 (admin 전용)
PATCH  /departments/{id}         - 부서 수정 (admin 전용)
DELETE /departments/{id}         - 부서 삭제 (admin 전용, FK SET NULL)
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.permissions import require_admin
from models.user import User
from schemas.department import (
    DepartmentCreateRequest,
    DepartmentNameCheckResponse,
    DepartmentResponse,
    DepartmentUpdateRequest,
)
from services import department_service
from utils.responses import no_content, ok

router = APIRouter()


def _to_data(dept) -> dict:
    return DepartmentResponse.model_validate(dept).model_dump(mode="json")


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
        db, name=payload.name, code=payload.code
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
        db, dept_id, name=payload.name, code=payload.code
    )
    return ok(_to_data(dept), message="Department updated")


@router.delete("/{dept_id}", summary="부서 삭제 (admin)")
async def delete_department(
    dept_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    await department_service.delete_department(db, dept_id)
    return no_content()
