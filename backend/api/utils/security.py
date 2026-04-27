# utils/security.py
"""보안 유틸: async Redis 세션 토큰 + 비밀번호 해싱(argon2)."""
import json
import secrets
from typing import Any

import redis.asyncio as aioredis
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from config import settings

# ---------- Redis 세션 (async) ----------
_client_kwargs: dict[str, Any] = {"decode_responses": True}
if settings.REDIS_PASSWORD:
    _client_kwargs["password"] = settings.REDIS_PASSWORD

_redis = aioredis.from_url(settings.REDIS_URL, **_client_kwargs)

SESSION_PREFIX = "session:"
DEFAULT_TTL_SECONDS = settings.SESSION_TTL_SECONDS  # 24h


async def redis_ping() -> None:
    """Redis 연결 헬스체크. 실패 시 예외 전파."""
    await _redis.ping()


async def create_access_token(
    user_id: str, extra: dict[str, Any] | None = None
) -> str:
    """랜덤 토큰 생성 후 Redis에 세션 적재, 토큰 문자열 반환."""
    token = secrets.token_urlsafe(32)
    payload: dict[str, Any] = {"sub": str(user_id)}
    if extra:
        payload.update(extra)
    await _redis.setex(SESSION_PREFIX + token, DEFAULT_TTL_SECONDS, json.dumps(payload))
    return token


async def decode_access_token(token: str) -> dict[str, Any] | None:
    """토큰으로 Redis 조회. 없으면 None.

    Sliding session: 조회 성공 시 TTL을 다시 24h로 갱신한다.
    """
    key = SESSION_PREFIX + token
    raw = await _redis.get(key)
    if raw is None:
        return None
    # 활성 사용자에 대해 세션 만료를 연장
    await _redis.expire(key, DEFAULT_TTL_SECONDS)
    return json.loads(raw)


async def revoke_access_token(token: str) -> None:
    """로그아웃 등에서 세션 삭제."""
    await _redis.delete(SESSION_PREFIX + token)


# ---------- 비밀번호 해싱 (argon2id) ----------
# 기존 DB 해시가 $argon2id$v=19$m=65536,t=3,p=4$... 형태였으므로
# argon2-cffi 의 기본 PasswordHasher (argon2id, m=65536, t=3, p=4) 와 호환됨.
_ph = PasswordHasher()


def hash_password(plain: str) -> str:
    """평문 비밀번호를 argon2id 해시로 변환."""
    return _ph.hash(plain)


def verify_password(plain: str, hashed: str | None) -> bool:
    """평문과 해시 비교. 일치하면 True, 아니면 False.

    DELETED 사용자 등에서 hashed_password 가 NULL 일 수 있으므로 None 안전 처리.
    """
    if not hashed or not plain:
        return False
    try:
        _ph.verify(hashed, plain)
        return True
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False
    except Exception:
        # 해시 포맷이 완전히 망가진 경우 등 방어적으로
        return False


def password_needs_rehash(hashed: str | None) -> bool:
    """저장된 해시가 현재 argon2 파라미터와 다른 경우 True.

    파라미터(메모리/시간 비용)가 향후 강화되었을 때 다음 로그인 시점에
    재해싱하기 위한 용도. 호출자가 True 면 verify_password 성공 후
    hash_password 로 다시 저장하면 된다.
    """
    if not hashed:
        return False
    try:
        return _ph.check_needs_rehash(hashed)
    except Exception:
        return False
