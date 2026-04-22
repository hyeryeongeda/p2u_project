from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Database (호스트에서 Docker PostgreSQL 접근)
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost:5432/app"
    SYNC_DATABASE_URL: str = "postgresql+psycopg2://user:pass@localhost:5432/app"  # Celery 워커용 (동기)

    # Redis (캐시, Celery 결과 백엔드)
    REDIS_URL: str = "redis://:password@localhost:6379/0"

    # RabbitMQ (Celery 메시지 브로커)
    RABBITMQ_URL: str = "amqp://admin:password@localhost:5672//"

    # P&ID
    PID_FILES_DIR: str = "/data/pid-files"
    MODEL_PATH: str = "/data/models/pid_detector.pt"

    class Config:
        env_file = ".env"


settings = Settings()
