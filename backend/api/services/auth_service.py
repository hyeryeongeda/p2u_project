"""Auth business logic (async)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.user import User, UserRole, UserStatus
from schemas.auth import LoginRequest, SignupRequest
from services import department_service
from utils.exceptions import (
    AccountDeleted,
    AccountPending,
    AccountRejected,
    InvalidCredentials,
    LoginIdAlreadyExists,
    TempPasswordExpired,
)
from utils.security import hash_password, verify_password


# ---------- 중복 체크 ----------
async def is_login_id_taken(db: AsyncSession, login_id: str) -> bool:
    """PENDING/ACTIVE/REJECTED 상태의 login_id만 점유. DELETED는 NULL이므로 자동 제외.

    저장은 항상 소문자 정규화된 형태로 들어가므로 비교도 소문자로.
    """
    normalized = (login_id or "").strip().lower()
    stmt = select(User.id).where(
        User.login_id == normalized,
        User.status.in_([UserStatus.PENDING, UserStatus.ACTIVE, UserStatus.REJECTED]),
    )
    return (await db.scalar(stmt)) is not None


# ---------- Signup ----------
async def signup(db: AsyncSession, payload: SignupRequest) -> User:
    # department 존재 확인 (없으면 NotFound 발생)
    await department_service.ensure_exists(db, payload.department_id)

    # race condition 안전망: 최종 트랜잭션 직전 재확인
    if await is_login_id_taken(db, payload.login_id):
        raise LoginIdAlreadyExists(payload.login_id)

    # 약관 동의 시각: schema 단계에서 terms_agreed=True를 강제했으므로
    # 여기 도달하면 항상 동의한 상태. 가입 시각으로 동의 시각 기록.
    # role 은 일반 가입에서는 항상 ENGINEER. (admin 승격은 admin 전용 API 로만)
    user = User(
        login_id=payload.login_id,
        hashed_password=hash_password(payload.password),
        name=payload.name,
        role=UserRole.ENGINEER,
        status=UserStatus.PENDING,
        department_id=payload.department_id,
        terms_agreed_at=datetime.now(timezone.utc),
    )
    db.add(user)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        # 동시 가입 레이스: 한 번 더 체크해서 정확한 코드 반환
        if await is_login_id_taken(db, payload.login_id):
            raise LoginIdAlreadyExists(payload.login_id)
        raise
    # department까지 함께 로드해서 응답 직렬화에 사용
    stmt = (
        select(User)
        .options(selectinload(User.department))
        .where(User.id == user.id)
    )
    user = await db.scalar(stmt)
    return user


# ---------- Login ----------
async def login(db: AsyncSession, payload: LoginRequest) -> User:
    login_id = (payload.login_id or "").strip().lower()
    stmt = (
        select(User)
        .options(selectinload(User.department))
        .where(User.login_id == login_id)
    )
    user = await db.scalar(stmt)
    # login_id가 없거나 비번 불일치 → 동일한 에러 (사용자 열람 방지)
    if not user or not verify_password(payload.password, user.hashed_password):
        raise InvalidCredentials()

    # status별 403 분화 (명세)
    if user.status == UserStatus.PENDING:
        raise AccountPending()
    if user.status == UserStatus.REJECTED:
        raise AccountRejected()
    if user.status == UserStatus.DELETED:
        raise AccountDeleted()

    # admin 발급 임시 비번이 만료된 상태면 로그인 거부 → admin 재발급 필요.
    # must_change_password 가 False 인 정상 비번은 expires_at 도 NULL 이라 무시됨.
    if (
        user.must_change_password
        and user.temp_password_expires_at is not None
        and datetime.now(timezone.utc) > user.temp_password_expires_at
    ):
        raise TempPasswordExpired()

    # ACTIVE만 통과
    return user
