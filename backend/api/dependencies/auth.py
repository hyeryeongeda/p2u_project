"""인증 의존성 (세션 기반, async)."""
from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import get_db
from models.user import User, UserStatus
from utils.security import decode_access_token

# Swagger UI에 Authorize 버튼을 띄워줌. auto_error=False 로 두면
# 헤더가 없을 때 FastAPI가 먼저 403 띄우지 않고 우리가 401로 처리할 수 있음.
bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Authorization 헤더의 세션 토큰을 검증하고 현재 사용자를 반환."""
    if credentials is None or not credentials.credentials:
        raise _unauthorized()

    token = credentials.credentials
    payload = await decode_access_token(token)
    if payload is None:
        raise _unauthorized("Invalid or expired session")

    user_id = payload.get("sub")
    if not user_id:
        raise _unauthorized("Malformed session payload")

    try:
        user_uuid = UUID(str(user_id))
    except (ValueError, TypeError):
        raise _unauthorized("Malformed session subject")

    user = await db.scalar(
        select(User)
        .options(selectinload(User.department))
        .where(User.id == user_uuid)
    )
    if user is None:
        raise _unauthorized("User no longer exists")
    if user.deleted_at is not None:
        raise _unauthorized("User is deleted")

    return user


async def get_current_active_user(
    user: User = Depends(get_current_user),
) -> User:
    """PENDING/SUSPENDED 등 비활성 상태를 걸러낸 사용자 반환."""
    if user.status != UserStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User is not active (status={user.status})",
        )
    return user
