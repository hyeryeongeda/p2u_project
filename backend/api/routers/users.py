"""User endpoints (본인): GET/PATCH/DELETE /users/me (async)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import get_current_user
from models.user import User
from schemas.user import MeResponse, UserUpdateRequest, UserUpdateResponse
from services import user_service
from utils.responses import no_content, ok

router = APIRouter()


@router.get("/me", summary="내 정보 조회")
async def read_me(current_user: User = Depends(get_current_user)):
    data = MeResponse.model_validate(current_user).model_dump(mode="json")
    return ok(data)


@router.patch("/me", summary="내 정보 수정 (password만 가능)")
async def update_me(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = await user_service.update_me(db, current_user, payload)
    data = UserUpdateResponse.model_validate(user).model_dump(mode="json")
    return ok(data, message="User updated")


@router.delete("/me", summary="회원 탈퇴 (scrubbed soft delete)")
async def delete_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await user_service.delete_me(db, current_user)
    return no_content()
