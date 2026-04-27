"""Auth endpoints: signup / login / logout / duplicate check (async)."""
from fastapi import APIRouter, Depends, Query, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import bearer_scheme
from schemas.auth import (
    EmployeeIdCheckResponse,
    LoginIdCheckResponse,
    LoginRequest,
    SignupRequest,
    SignupResponse,
)
from services import auth_service
from utils.responses import no_content, ok
from utils.security import create_access_token, revoke_access_token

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


@router.get("/check/employee-id", summary="employee_id 중복 확인")
async def check_employee_id(
    employee_id: str = Query(..., min_length=1, max_length=100),
    db: AsyncSession = Depends(get_db),
):
    normalized = employee_id.strip()
    if not normalized.startswith("EMP-"):
        return ok(
            EmployeeIdCheckResponse(
                employee_id=normalized, available=False
            ).model_dump(),
            message="employee_id must start with 'EMP-'",
        )
    taken = await auth_service.is_employee_id_taken(db, normalized)
    return ok(
        EmployeeIdCheckResponse(
            employee_id=normalized, available=not taken
        ).model_dump()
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
            "code": user.department.code,
        }
    data = {
        "user_id": str(user.id),
        "login_id": user.login_id,
        "name": user.name,
        "role": user.role.value,
        "employee_id": user.employee_id,
        "status": user.status.value,
        "department": department,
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
