"""Auth endpoints: signup / login / duplicate check."""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from database import get_db
from schemas.auth import (
    EmployeeIdCheckResponse,
    LoginIdCheckResponse,
    LoginRequest,
    LoginResponse,
    SignupRequest,
    SignupResponse,
)
from services import auth_service
from utils.responses import ok

router = APIRouter()


@router.get("/check/login-id", summary="login_id 중복 확인")
def check_login_id(
    login_id: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
):
    taken = auth_service.is_login_id_taken(db, login_id)
    return ok(
        LoginIdCheckResponse(login_id=login_id, available=not taken).model_dump()
    )


@router.get("/check/employee-id", summary="employee_id 중복 확인")
def check_employee_id(
    employee_id: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
):
    taken = auth_service.is_employee_id_taken(db, employee_id)
    return ok(
        EmployeeIdCheckResponse(employee_id=employee_id, available=not taken).model_dump()
    )


@router.post("/signup", summary="회원가입 요청 (PENDING 생성)")
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    user = auth_service.signup(db, payload)
    data = SignupResponse.model_validate(user).model_dump(mode="json")
    return ok(
        data,
        message="Signup request submitted. Waiting for admin approval.",
        status_code=status.HTTP_202_ACCEPTED,
    )


@router.post("/login", summary="로그인")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = auth_service.login(db, payload)
    data = {
        "user_id": str(user.id),
        "login_id": user.login_id,
        "role": user.role.value,
        "employee_id": user.employee_id,
        "status": user.status.value,
    }
    return ok(data, message="Login successful")
