"""Application settings."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    APP_NAME: str = "P&ID Detection API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Database (PostgreSQL 가정)
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/pid_app"

    # Redis / Session
    REDIS_URL: str = "redis://redis:6379/0"
    REDIS_PASSWORD: str = ""  # utils/security.py가 선택적으로 client kwargs에 주입
    SESSION_TTL_SECONDS: int = 60 * 60 * 24  # 24h

    # Celery / Messaging
    RABBITMQ_URL: str = "amqp://guest:guest@rabbitmq:5672//"

    # CORS
    CORS_ORIGINS: list[str] = ["*"]

    # File uploads
    UPLOAD_DIR: Path = Path("./backups/drawings")
    RESULT_DIR: Path = Path("./backups/results")
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_DRAWING_EXTS: set[str] = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}

    # ML
    ML_MODEL_PATH: Path = Path("./models/pid_detector.pt")
    ML_DEVICE: str = "cpu"
    ML_CONFIDENCE_THRESHOLD: float = 0.25
    ML_IOU_THRESHOLD: float = 0.45

    # Dummy inference (진행률 시뮬레이션 — 진짜 ML 붙으면 False)
    USE_DUMMY_INFERENCE: bool = True
    DUMMY_INFERENCE_SLEEP: float = 0.2  # step 당 sleep, 70 step → 약 14s

    # Seed admin (최초 admin 계정 - DB 비어있으면 부팅 시 생성)
    SEED_ADMIN_LOGIN_ID: str = "admin@test.com"
    SEED_ADMIN_PASSWORD: str = "admin"
    SEED_ADMIN_NAME: str = "관리자"
    SEED_ADMIN_DEPARTMENT_NAME: str = "관리부"
    SEED_ADMIN_DEPARTMENT_CODE: str = "ADMIN"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
