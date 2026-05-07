"""User endpoints (본인): GET/PATCH/DELETE /users/me + 공유 대상 검색 (async)."""
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import get_current_active_user, get_current_user
from models.user import User
from schemas.department import DepartmentBriefResponse
from schemas.user import (
    MeResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    UserSearchItem,
)
from services import user_service
from utils.responses import no_content, ok

router = APIRouter()


@router.get("/me", summary="내 정보 조회")
async def read_me(current_user: User = Depends(get_current_user)):
    data = MeResponse.model_validate(current_user).model_dump(mode="json")
    return ok(data)


@router.patch("/me/password", summary="내 비밀번호 변경 (현재 비밀번호 검증)")
async def change_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = await user_service.change_password(db, current_user, payload)
    data = PasswordChangeResponse.model_validate(user).model_dump(mode="json")
    return ok(data, message="Password updated")


@router.delete("/me", summary="회원 탈퇴 (scrubbed soft delete)")
async def delete_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await user_service.delete_me(db, current_user)
    return no_content()


@router.get("/search", summary="공유 대상 사용자 검색 (자동완성)")
async def search_users(
    q: str = Query(..., min_length=2, max_length=100, description="이름 또는 이메일 부분 일치"),
    department_id: uuid.UUID | None = Query(default=None, description="부서로 좁힘"),
    drawing_id: uuid.UUID | None = Query(
        default=None,
        description="주면 해당 도면 owner 와 이미 active grant 보유자 제외",
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await user_service.search_users_for_share(
        db,
        current_user,
        q=q,
        department_id=department_id,
        drawing_id=drawing_id,
        skip=skip,
        limit=limit,
    )
    return ok(
        {
            "items": [
                UserSearchItem(
                    id=u.id,
                    login_id=u.login_id,
                    name=u.name,
                    department=(
                        DepartmentBriefResponse.model_validate(u.department)
                        if u.department is not None
                        else None
                    ),
                ).model_dump(mode="json")
                for u in items
            ],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )
