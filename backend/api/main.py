"""FastAPI application entry point."""
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from config import settings
from database import AsyncSessionLocal
from models.department import Department
from models.department_manager import DepartmentManager
from models.user import User, UserRole, UserStatus
from routers import (
    admin_users,
    auth,
    departments,
    drawings,
    grants,
    health,
    notifications,
    users,
)
from utils.responses import register_exception_handlers
from utils.security import hash_password


# P&ID 워크플로 기준 부서 트리. (name, parent_name) — parent_name=None 은 root.
# - 관리부      : admin 계정용 root.
# - 엔지니어링본부 : 도면 작성/검토 본부 root.
#   ├ 공정설계팀  : P&ID 도면 작성(공정 흐름).
#   ├ 배관설계팀  : P&ID 배관 라인 작성.
#   ├ 계장설계팀  : P&ID 계장 심볼 작성.
#   ├ 공정기술팀  : 운영/검토 엔지니어 (seed 일반 사용자 소속).
#   └ 도면관리팀  : 인식 결과/도면 등록·이력 관리.
_SEED_DEPARTMENT_TREE: list[tuple[str, str | None]] = [
    ("관리부", None),
    ("엔지니어링본부", None),
    ("공정설계팀", "엔지니어링본부"),
    ("배관설계팀", "엔지니어링본부"),
    ("계장설계팀", "엔지니어링본부"),
    ("공정기술팀", "엔지니어링본부"),
    ("도면관리팀", "엔지니어링본부"),
]


async def _ensure_seed_departments(db) -> dict[str, Department]:
    """부서 트리를 idempotent 하게 보장한다.

    이미 존재하는 부서는 parent_id 를 덮어쓰지 않는다 (운영자가 트리를
    재배치한 경우 시드가 되돌리지 않도록). 새로 생성되는 부서만 정의된
    parent 와 연결된다. 결과로 name → Department 매핑을 반환한다.
    """
    created: dict[str, Department] = {}
    for name, parent_name in _SEED_DEPARTMENT_TREE:
        dept = await db.scalar(select(Department).where(Department.name == name))
        if dept is None:
            parent_id = None
            if parent_name is not None:
                parent = created.get(parent_name) or await db.scalar(
                    select(Department).where(Department.name == parent_name)
                )
                if parent is not None:
                    parent_id = parent.id
            dept = Department(name=name, parent_id=parent_id)
            db.add(dept)
            await db.flush()  # dept.id 확보 (이후 자식 부서가 부모로 참조)
        created[name] = dept
    return created


async def _ensure_seed_users() -> None:
    """DB 초기 시드: 부서 트리 + 관리자 + 일반 사용자 + 팀장(매니저)을 보장한다.

    환경변수(SEED_ADMIN_*, SEED_USER_*, SEED_MANAGER_*)로 덮어쓸 수 있으며 기본값은:
      admin    : admin@ssafy.com / admin (관리부 / ADMIN)
      engineer : ssafy@ssafy.com / !ssafy123 (공정기술팀 / ENG)
      managers : manager-proc@ssafy.com / !manager123 (공정설계팀)
                 manager-eng@ssafy.com  / !manager123 (공정기술팀)

    각 사용자는 login_id 로 존재 여부를 확인하므로 재시작해도 중복 생성되지
    않는다(idempotent). 매니저는 추가로 department_managers 매핑까지 보장한다.
    """
    async with AsyncSessionLocal() as db:
        try:
            now = datetime.now(timezone.utc)

            depts = await _ensure_seed_departments(db)

            def _dept_id(name: str) -> uuid.UUID | None:
                d = depts.get(name)
                return d.id if d is not None else None

            # 1) admin 시드 (login_id 로 존재 확인 → 재시작 안전)
            admin_exists = await db.scalar(
                select(User.id).where(User.login_id == settings.SEED_ADMIN_LOGIN_ID)
            )
            if not admin_exists:
                db.add(
                    User(
                        login_id=settings.SEED_ADMIN_LOGIN_ID,
                        hashed_password=hash_password(settings.SEED_ADMIN_PASSWORD),
                        name=settings.SEED_ADMIN_NAME,
                        role=UserRole.ADMIN,
                        status=UserStatus.ACTIVE,
                        department_id=_dept_id(settings.SEED_ADMIN_DEPARTMENT_NAME),
                        terms_agreed_at=now,
                    )
                )

            # 2) 일반 사용자 시드 (engineer, ACTIVE — 별도 승인 없이 바로 로그인 가능)
            user_exists = await db.scalar(
                select(User.id).where(User.login_id == settings.SEED_USER_LOGIN_ID)
            )
            if not user_exists:
                db.add(
                    User(
                        login_id=settings.SEED_USER_LOGIN_ID,
                        hashed_password=hash_password(settings.SEED_USER_PASSWORD),
                        name=settings.SEED_USER_NAME,
                        role=UserRole.ENGINEER,
                        status=UserStatus.ACTIVE,
                        department_id=_dept_id(settings.SEED_USER_DEPARTMENT_NAME),
                        terms_agreed_at=now,
                    )
                )

            # 3) 팀장(매니저) 시드 + department_managers 매핑.
            #    grant 승인 플로우(PENDING_LEAD/PENDING_CHIEF) 데모용으로 부서당 1명.
            manager_seeds = (
                (
                    settings.SEED_MANAGER_PROC_LOGIN_ID,
                    settings.SEED_MANAGER_PROC_PASSWORD,
                    settings.SEED_MANAGER_PROC_NAME,
                    settings.SEED_MANAGER_PROC_DEPARTMENT_NAME,
                ),
                (
                    settings.SEED_MANAGER_ENG_LOGIN_ID,
                    settings.SEED_MANAGER_ENG_PASSWORD,
                    settings.SEED_MANAGER_ENG_NAME,
                    settings.SEED_MANAGER_ENG_DEPARTMENT_NAME,
                ),
            )
            for login_id, password, name, dept_name in manager_seeds:
                dept_id = _dept_id(dept_name)
                if dept_id is None:
                    # 부서 트리에 없는 부서면 매핑 생성 불가 — 스킵
                    continue
                manager = await db.scalar(
                    select(User).where(User.login_id == login_id)
                )
                if manager is None:
                    manager = User(
                        login_id=login_id,
                        hashed_password=hash_password(password),
                        name=name,
                        role=UserRole.MANAGER,
                        status=UserStatus.ACTIVE,
                        department_id=dept_id,
                        terms_agreed_at=now,
                    )
                    db.add(manager)
                    await db.flush()  # manager.id 확보

                # department_managers 매핑 (PK: department_id+user_id)
                link_exists = await db.scalar(
                    select(DepartmentManager.user_id).where(
                        DepartmentManager.department_id == dept_id,
                        DepartmentManager.user_id == manager.id,
                    )
                )
                if not link_exists:
                    db.add(
                        DepartmentManager(
                            department_id=dept_id,
                            user_id=manager.id,
                            # assigned_by 는 시스템 시드이므로 NULL 로 둔다.
                        )
                    )

            await db.commit()
        except Exception:
            await db.rollback()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    # 스키마는 Alembic 마이그레이션으로 관리. 부팅 시 create_all 대신
    # `alembic upgrade head`로 적용. (S14P31S306-179)
    # Base.metadata.create_all(bind=engine)
    await _ensure_seed_users()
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
app.include_router(
    notifications.router,
    prefix=f"{API_PREFIX}/notifications",
    tags=["Notification"],
)
