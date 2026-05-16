"""알림 Redis Pub/Sub publisher.

채널 규약: ``notif:user:{user_id}`` — 사용자 한 명에게 fan-in 되는 단일 채널.
구독자(SSE stream 라우터) 는 자기 자신의 user_id 채널만 subscribe.

진행률 키(`progress:*`) 와 prefix 가 다르므로 충돌 없음. TTL 개념이 없는
Pub/Sub 이라 keyspace 사용량에 영향 없음.

publish 실패는 호출자에게 raise 하지 않는다 — DB row 가 SoT 이므로 재접속
시 `?since=` 백필로 복구되며, 라이브 푸시 1회 손실로 데이터가 유실되지
않는다. (이 책임 분담을 깨면 ghost 알림이 생기므로 주의.)
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import redis
import redis.asyncio as aioredis

from config import settings

logger = logging.getLogger(__name__)

_client_kwargs: dict[str, Any] = {"decode_responses": True}
if settings.REDIS_PASSWORD:
    _client_kwargs["password"] = settings.REDIS_PASSWORD

# progress.py 와 같은 패턴: 모듈 로드 시 1회 생성 후 재사용.
# pubsub subscriber 는 별도 클라이언트로 잡는다 (C3 라우터에서).
_redis = aioredis.from_url(settings.REDIS_URL, **_client_kwargs)
_sync_redis = redis.Redis.from_url(settings.REDIS_URL, **_client_kwargs)

CHANNEL_PREFIX = "notif:user:"


def channel_for(user_id: uuid.UUID | str) -> str:
    """user 채널 키. 라우터 subscribe 와 publish 가 같은 키를 쓰도록 단일 헬퍼."""
    return f"{CHANNEL_PREFIX}{user_id}"


def _serialize(message: dict) -> str:
    """SSE data 로 그대로 흘려보낼 JSON 직렬화.

    UUID / datetime 은 ISO 문자열로 변환. 호출자는 가능하면 미리 stringify 해
    오지만, 누락 대비.
    """
    return json.dumps(message, ensure_ascii=False, default=str)


# ---------- async (FastAPI 런타임) ----------
async def publish_async(user_id: uuid.UUID | str, message: dict) -> None:
    """알림 1건을 user 채널로 publish. 실패는 로깅만."""
    try:
        await _redis.publish(channel_for(user_id), _serialize(message))
    except Exception:
        logger.warning(
            "notification publish (async) failed: user=%s type=%s",
            user_id,
            message.get("type"),
            exc_info=True,
        )


# ---------- sync (Celery worker) ----------
def publish_sync(user_id: uuid.UUID | str, message: dict) -> None:
    """알림 1건을 user 채널로 publish (sync, Celery worker용)."""
    try:
        _sync_redis.publish(channel_for(user_id), _serialize(message))
    except Exception:
        logger.warning(
            "notification publish (sync) failed: user=%s type=%s",
            user_id,
            message.get("type"),
            exc_info=True,
        )


# ---------- subscribe (SSE stream 라우터용) ----------
async def subscribe_async(user_id: uuid.UUID | str):
    """user 채널에 subscribe → JSON 문자열을 흘려보내는 async generator.

    SSE 라우터가 라이브 푸시 루프로 사용. 호출자 task 가 cancel 되면
    finally 블록에서 unsubscribe + 연결 정리. Redis 클라이언트 내부 details
    를 라우터 밖으로 새지 않게 캡슐화한다.

    publisher 가 이미 직렬화된 JSON 문자열을 publish 하므로 그대로 yield.
    파싱은 호출자가 dedupe 등의 목적으로 필요할 때만 수행.
    """
    channel = channel_for(user_id)
    pubsub = _redis.pubsub()
    try:
        await pubsub.subscribe(channel)
        async for msg in pubsub.listen():
            if msg.get("type") != "message":
                continue
            yield msg["data"]
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:
            logger.debug(
                "pubsub cleanup error (channel=%s)", channel, exc_info=True
            )
