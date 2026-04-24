"""Database engine, session, and base class."""
from typing import AsyncGenerator, Generator

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from config import settings
from models.base import Base

# ---------- Async (FastAPI 런타임용) ----------
engine = create_async_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    echo=settings.DEBUG,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency: AsyncSession yield, 자동 close."""
    async with AsyncSessionLocal() as session:
        yield session


# ---------- Sync (Celery worker 등 sync 컨텍스트용) ----------
# async URL을 sync 드라이버로 치환. DATABASE_URL을 단일 진실의 원천으로 유지.
_sync_url = settings.DATABASE_URL.replace("+asyncpg", "+psycopg")

sync_engine = create_engine(
    _sync_url,
    pool_pre_ping=True,
    echo=settings.DEBUG,
)

SessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False,
)


def get_sync_db() -> Generator[Session, None, None]:
    """Sync DB 세션 (Celery task 등에서 사용)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


__all__ = [
    "Base",
    "engine",
    "AsyncSessionLocal",
    "get_db",
    "sync_engine",
    "SessionLocal",
    "get_sync_db",
]
