"""Auth endpoints: signup / login / logout / duplicate check (async)."""
from fastapi import APIRouter, Depends, Query, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import bearer_scheme, get_current_user
from models.user import User
from schemas.auth import (
    LoginIdCheckResponse,
    LoginRequest,
    SignupRequest,
    SignupResponse,
)
from services import auth_service
from utils.responses import no_content, ok
from utils.security import (
    create_access_token,
    invalidate_user_sessions,
    revoke_access_token,
)

router = APIRouter()


@router.get("/check/login-id", summary="login_id(이메일) 중복 확인")
async def check_login_id(
    login_id: EmailStr = Query(...),
    db: AsyncSession = Depends(get_db),
):
    normalized = login_id.lower()
    taken = await auth_service.is_login_id_taken(db, normalized)
    return ok(
        LoginIdCheckResponse(login_id=normalized, available=not taken).model_dump()
    )


@router.post("/signup", summary="회원가입 요청 (PENDING 생성)")
async def signup(payload: SignupRequest, db: AsyncSession = Depends(get_db)):
    user = await auth_service.signup(db, payload)
    data = SignupResponse.model_validate(user).model_dump(mode="json")
    return ok(
        data,
        message="Signup request submitted. Waiting for admin approval.",
        status_code=status.HTTP_202_ACCEPTED,
    )


@router.post("/login", summary="로그인")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await auth_service.login(db, payload)
    token = await create_access_token(
        str(user.id), extra={"role": user.role.value}
    )
    department = None
    if user.department is not None:
        department = {
            "id": str(user.department.id),
            "name": user.department.name,
        }
    data = {
        "user_id": str(user.id),
        "login_id": user.login_id,
        "name": user.name,
        "role": user.role.value,
        "status": user.status.value,
        "department": department,
        # admin 이 임시 비번을 발급한 상태이면 클라이언트가 강제 변경 화면으로 라우팅.
        "must_change_password": user.must_change_password,
        "access_token": token,
        "token_type": "bearer",
    }
    return ok(data, message="Login successful")


@router.post("/logout", summary="로그아웃 (세션 토큰 폐기)")
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    if credentials and credentials.credentials:
        await revoke_access_token(credentials.credentials)
    return no_content()


@router.post("/logout-all", summary="모든 세션 종료 (현재 사용자 본인)")
async def logout_all(current_user: User = Depends(get_current_user)):
    """현재 사용자의 모든 세션을 무효화한다.

    sentinel 방식: user_min_iat 키를 now+1 로 박아 그 이전 발급된 모든 토큰을
    decode 단계에서 거부. 다른 디바이스/브라우저의 세션도 즉시 무효화됨.
    보안 사고(분실/탈취 의심) 시 사용자 트리거용.
    """
    await invalidate_user_sessions(str(current_user.id))
    return no_content()
