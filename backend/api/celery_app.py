"""Celery application instance."""
from celery import Celery

from config import settings

celery_app = Celery(
    "pid_worker",
    broker=settings.RABBITMQ_URL,
    backend=settings.REDIS_URL,
    include=["tasks.example", "tasks.inference", "tasks.health", "tasks.overlay"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Seoul",
    enable_utc=True,
    task_track_started=True,
    result_expires=3600,
)
