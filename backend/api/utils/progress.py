"""분석 진행률 추적 (Redis 기반).

drawing_id 별로 0~100 정수 진행률을 Redis에 저장.
- Celery worker(sync)가 분석 단계마다 `set_progress_sync`로 갱신
- FastAPI status API(async)가 `get_progress`로 조회해 응답에 포함
"""
import uuid
from typing import Any

import redis
import redis.asyncio as aioredis

from config import settings

DrawingId = uuid.UUID | str

_client_kwargs: dict[str, Any] = {"decode_responses": True}
if settings.REDIS_PASSWORD:
    _client_kwargs["password"] = settings.REDIS_PASSWORD

_redis = aioredis.from_url(settings.REDIS_URL, **_client_kwargs)
_sync_redis = redis.Redis.from_url(settings.REDIS_URL, **_client_kwargs)

PROGRESS_PREFIX = "progress:"
DEFAULT_TTL_SECONDS = 60 * 60  # 1시간


# ---------- async (FastAPI 런타임) ----------
async def set_progress(drawing_id: DrawingId, percent: int) -> None:
    """진행률을 Redis에 저장 (1시간 TTL). percent는 0~100 범위로 clamp."""
    percent = max(0, min(100, percent))
    await _redis.setex(f"{PROGRESS_PREFIX}{drawing_id}", DEFAULT_TTL_SECONDS, percent)


async def get_progress(drawing_id: DrawingId) -> int:
    """진행률 조회. 키가 없으면 0 반환."""
    raw = await _redis.get(f"{PROGRESS_PREFIX}{drawing_id}")
    return int(raw) if raw is not None else 0


async def clear_progress(drawing_id: DrawingId) -> None:
    """분석 종료 후 진행률 키 정리."""
    await _redis.delete(f"{PROGRESS_PREFIX}{drawing_id}")


# ---------- sync (Celery worker) ----------
def set_progress_sync(drawing_id: DrawingId, percent: int) -> None:
    """진행률 저장 (sync, Celery worker용)."""
    percent = max(0, min(100, percent))
    _sync_redis.setex(f"{PROGRESS_PREFIX}{drawing_id}", DEFAULT_TTL_SECONDS, percent)


def clear_progress_sync(drawing_id: DrawingId) -> None:
    """진행률 키 정리 (sync, Celery worker용)."""
    _sync_redis.delete(f"{PROGRESS_PREFIX}{drawing_id}")
