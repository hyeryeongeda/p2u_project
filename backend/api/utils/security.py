# utils/security.py
"""보안 유틸: Redis 세션 토큰 + 비밀번호 해싱(argon2)."""
import json
import secrets
from typing import Any

import redis
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError, VerificationError

from config import settings

# ---------- Redis 세션 ----------
# Redis 클라이언트 (프로젝트에서 이미 만든 게 있으면 그걸 재사용하세요)
_redis = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)

SESSION_PREFIX = "session:"
DEFAULT_TTL_SECONDS = getattr(settings, "SESSION_TTL_SECONDS", 60 * 60 * 24)  # 24h


def create_access_token(user_id: str, extra: dict[str, Any] | None = None) -> str:
    """랜덤 토큰 생성 후 Redis에 세션 적재, 토큰 문자열 반환."""
    token = secrets.token_urlsafe(32)
    payload: dict[str, Any] = {"sub": str(user_id)}
    if extra:
        payload.update(extra)
    _redis.setex(SESSION_PREFIX + token, DEFAULT_TTL_SECONDS, json.dumps(payload))
    return token


def decode_access_token(token: str) -> dict[str, Any] | None:
    """토큰으로 Redis 조회. 없으면 None."""
    raw = _redis.get(SESSION_PREFIX + token)
    if raw is None:
        return None
    return json.loads(raw)


def revoke_access_token(token: str) -> None:
    """로그아웃 등에서 세션 삭제."""
    _redis.delete(SESSION_PREFIX + token)


# ---------- 비밀번호 해싱 (argon2id) ----------
# 기존 DB 해시가 $argon2id$v=19$m=65536,t=3,p=4$... 형태였으므로
# argon2-cffi 의 기본 PasswordHasher (argon2id, m=65536, t=3, p=4) 와 호환됨.
_ph = PasswordHasher()


def hash_password(plain: str) -> str:
    """평문 비밀번호를 argon2id 해시로 변환."""
    return _ph.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """평문과 해시 비교. 일치하면 True, 아니면 False."""
    try:
        _ph.verify(hashed, plain)
        return True
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False
    except Exception:
        # 해시 포맷이 완전히 망가진 경우 등 방어적으로
        return False