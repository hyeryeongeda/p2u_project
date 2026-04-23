"""FastAPI application entry point."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from config import settings
from database import AsyncSessionLocal
from ml.model_loader import model_loader
from models.user import User, UserRole, UserStatus
from routers import admin_users, auth, drawings, health, users
from utils.responses import register_exception_handlers
from utils.security import hash_password


async def _ensure_seed_admin() -> None:
    """DB에 admin이 하나도 없으면 seed admin 생성."""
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

            admin = User(
                login_id=settings.SEED_ADMIN_LOGIN_ID,
                employee_id=settings.SEED_ADMIN_EMPLOYEE_ID,
                hashed_password=hash_password(settings.SEED_ADMIN_PASSWORD),
                role=UserRole.ADMIN,
                status=UserStatus.ACTIVE,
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
    model_loader.load()

    # 업로드/결과 디렉터리 보장
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    settings.RESULT_DIR.mkdir(parents=True, exist_ok=True)

    yield

    # Shutdown
    model_loader.unload()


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
app.include_router(admin_users.router, prefix=f"{API_PREFIX}/admin", tags=["Admin"])
app.include_router(drawings.router, prefix=f"{API_PREFIX}/drawings", tags=["Drawing"])
