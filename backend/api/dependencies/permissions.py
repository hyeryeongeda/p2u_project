# dependencies/permissions.py
from fastapi import Depends, HTTPException, status

from dependencies.auth import get_current_active_user
from models.user import User, UserRole


async def require_admin(user: User = Depends(get_current_active_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privilege required",
        )
    return user


async def require_manager_or_admin(
    user: User = Depends(get_current_active_user),
) -> User:
    """ADMIN 또는 MANAGER 만 통과. MANAGER 가 어떤 부서장인지 검증은 라우터 레벨에서."""
    if user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager or admin privilege required",
        )
    return user
