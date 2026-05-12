"""분석 진행률 추적 (Redis 기반).

drawing_id 별로 0~100 정수 진행률을 Redis에 저장.
- Celery worker(sync)가 분석 단계마다 `set_progress_sync`로 갱신
- FastAPI status API(async)가 `get_progress`로 조회해 응답에 포함

긴 stage(SAHI, OCR 등) 내부에서 매 iteration emit 하면 Redis 호출이 폭주하므로
`ProgressThrottler` 를 끼워 같은 %·짧은 간격 호출을 흡수한다.
"""
import time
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
DETAIL_PREFIX   = "progress_detail:"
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


# ---------- 세부 진행 (step / current / total) ----------
def set_progress_detail_sync(drawing_id: DrawingId, step: str, current: int, total: int) -> None:
    """스테이지 내 세부 진행 저장 (sync, Celery worker용)."""
    import json
    payload = json.dumps({"step": step, "current": current, "total": total})
    _sync_redis.setex(f"{DETAIL_PREFIX}{drawing_id}", DEFAULT_TTL_SECONDS, payload)


async def get_progress_detail(drawing_id: DrawingId) -> dict | None:
    """세부 진행 조회. 키가 없으면 None 반환."""
    import json
    raw = await _redis.get(f"{DETAIL_PREFIX}{drawing_id}")
    return json.loads(raw) if raw is not None else None


def clear_progress_detail_sync(drawing_id: DrawingId) -> None:
    """세부 진행 키 정리 (sync, Celery worker용)."""
    _sync_redis.delete(f"{DETAIL_PREFIX}{drawing_id}")


# ---------- Throttler ----------
class ProgressThrottler:
    """긴 stage 내부 fine-grained emit 흡수용.

    같은 percent 또는 `min_interval` 미만 간격의 emit 은 skip.
    경계 percent(0, 100) 는 항상 통과 — 시작/완료 시점을 빠뜨리지 않기 위해.

    사용 예:
        throttler = ProgressThrottler(min_interval=0.2)
        for i, tile in enumerate(tiles):
            ...
            throttler.emit_sync(drawing_id, int(i / total * 100))
    """

    __slots__ = ("min_interval", "_last_pct", "_last_ts")

    def __init__(self, min_interval: float = 0.2) -> None:
        # 200ms 기본 — 사용자 polling 주기(보통 1~2초)에 비해 충분히 자주 갱신되면서
        # 추론 1회당 추가 부하는 사실상 0.
        self.min_interval = min_interval
        self._last_pct: int = -1
        self._last_ts: float = 0.0

    def _should_emit(self, percent: int) -> bool:
        if percent == self._last_pct:
            return False
        # 경계값은 throttle skip 금지
        if percent in (0, 100):
            return True
        now = time.monotonic()
        if now - self._last_ts < self.min_interval:
            return False
        return True

    def _record(self, percent: int) -> None:
        self._last_pct = percent
        self._last_ts = time.monotonic()

    def emit_sync(self, drawing_id: DrawingId, percent: int) -> None:
        """sync emit (Celery worker 내부). clamp + throttle 후 Redis 갱신."""
        percent = max(0, min(100, percent))
        if not self._should_emit(percent):
            return
        set_progress_sync(drawing_id, percent)
        self._record(percent)

    async def emit(self, drawing_id: DrawingId, percent: int) -> None:
        """async emit (FastAPI/async 컨텍스트용). clamp + throttle 후 Redis 갱신."""
        percent = max(0, min(100, percent))
        if not self._should_emit(percent):
            return
        await set_progress(drawing_id, percent)
        self._record(percent)
