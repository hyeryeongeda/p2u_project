"""FastAPI application entry point."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from config import settings
from database import AsyncSessionLocal
from models.department import Department
from models.user import User, UserRole, UserStatus
from routers import (
    admin_users,
    auth,
    departments,
    drawings,
    grants,
    health,
    users,
)
from utils.responses import register_exception_handlers
from utils.security import hash_password


async def _ensure_seed_admin() -> None:
    """DB에 admin이 하나도 없으면 seed admin + 기본 관리부서를 생성.

    환경변수(SEED_ADMIN_*)로 덮어쓸 수 있으며, 기본값은
      login_id : admin@test.com
      password : admin
      name     : 관리자
      부서     : 관리부 (code=ADMIN)
    """
    async with AsyncSessionLocal() as db:
        try:
            has_admin = await db.scalar(
                select(User.id).where(
                    User.role == UserRole.ADMIN,
                    User.status == UserStatus.ACTIVE,
                )
            )
            if has_admin:
                return

            # 1) 기본 관리부서 보장
            dept = await db.scalar(
                select(Department).where(
                    Department.name == settings.SEED_ADMIN_DEPARTMENT_NAME
                )
            )
            if dept is None:
                dept = Department(
                    name=settings.SEED_ADMIN_DEPARTMENT_NAME,
                    code=settings.SEED_ADMIN_DEPARTMENT_CODE,
                )
                db.add(dept)
                await db.flush()  # dept.id 확보

            # 2) seed admin 생성 (시스템 시드라 약관 동의 시각도 기록)
            admin = User(
                login_id=settings.SEED_ADMIN_LOGIN_ID,
                hashed_password=hash_password(settings.SEED_ADMIN_PASSWORD),
                name=settings.SEED_ADMIN_NAME,
                role=UserRole.ADMIN,
                status=UserStatus.ACTIVE,
                department_id=dept.id,
                terms_agreed_at=datetime.now(timezone.utc),
            )
            db.add(admin)
            await db.commit()
        except Exception:
            await db.rollback()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    # 스키마는 Alembic 마이그레이션으로 관리. 부팅 시 create_all 대신
    # `alembic upgrade head`로 적용. (S14P31S306-179)
    # Base.metadata.create_all(bind=engine)
    await _ensure_seed_admin()
    # NOTE: ML 모델 로딩은 worker 컨테이너의 worker_process_init 시그널이 담당.
    # web 컨테이너에는 torch/ultralytics 가 없으므로 여기서 호출 안 함.

    # 업로드/결과 디렉터리 보장
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    settings.RESULT_DIR.mkdir(parents=True, exist_ok=True)

    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 전역 예외 핸들러 (표준 응답 포맷)
register_exception_handlers(app)

API_PREFIX = "/api/v1"
app.include_router(health.router, prefix=API_PREFIX, tags=["Health"])
app.include_router(auth.router, prefix=f"{API_PREFIX}/auth", tags=["Auth"])
app.include_router(users.router, prefix=f"{API_PREFIX}/users", tags=["User"])
app.include_router(
    departments.router, prefix=f"{API_PREFIX}/departments", tags=["Department"]
)
app.include_router(admin_users.router, prefix=f"{API_PREFIX}/admin", tags=["Admin"])
app.include_router(drawings.router, prefix=f"{API_PREFIX}/drawings", tags=["Drawing"])
app.include_router(grants.router, prefix=f"{API_PREFIX}/grants", tags=["Grant"])
