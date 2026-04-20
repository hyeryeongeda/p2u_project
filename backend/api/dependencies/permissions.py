from functools import wraps
from typing import List

from fastapi import Depends, HTTPException, status

from dependencies.auth import get_current_user
from models.user import User


class RoleRequired:
    """특정 역할만 접근을 허용하는 의존성"""

    def __init__(self, allowed_roles: List[str]):
        self.allowed_roles = allowed_roles

    async def __call__(self, user: User = Depends(get_current_user)) -> User:
        if user.role.name not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role.name}' does not have permission",
            )
        return user


# 사전 정의된 권한 의존성
require_admin = RoleRequired(["ADMIN"])
require_manager = RoleRequired(["ADMIN", "MANAGER"])
require_any = RoleRequired(["ADMIN", "MANAGER", "USER"])
