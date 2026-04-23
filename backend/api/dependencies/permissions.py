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
