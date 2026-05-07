# utils/security.py
"""보안 유틸: async Redis 세션 토큰 + 비밀번호 해싱(argon2)."""
import json
import secrets
import time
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
# 사용자별 세션 무효화 sentinel 키 prefix. 값은 "이 시각 이전에 발급된 토큰은
# 모두 무효" 라는 Unix epoch 초. 비번 변경 / 임시 비번 발급 시 갱신.
USER_MIN_IAT_PREFIX = "user_min_iat:"
# Idle TTL — 매 요청마다 갱신되는 sliding 만료. 활성 사용자는 무한 연장.
DEFAULT_TTL_SECONDS = settings.SESSION_TTL_SECONDS
# Absolute TTL — 발급 시각으로부터의 절대 만료. sliding 과 무관하게 강제 종료.
ABSOLUTE_TTL_SECONDS = settings.SESSION_ABSOLUTE_TTL_SECONDS


async def redis_ping() -> None:
    """Redis 연결 헬스체크. 실패 시 예외 전파."""
    await _redis.ping()


async def create_access_token(
    user_id: str, extra: dict[str, Any] | None = None
) -> str:
    """랜덤 토큰 생성 후 Redis에 세션 적재, 토큰 문자열 반환.

    payload 에 abs_exp(absolute expiry, Unix epoch 초)를 박아둔다 — sliding
    이 무한히 연장돼도 이 시각을 넘기면 decode 단계에서 세션이 폐기된다.
    """
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": now,
        "abs_exp": now + ABSOLUTE_TTL_SECONDS,
    }
    if extra:
        payload.update(extra)
    await _redis.setex(SESSION_PREFIX + token, DEFAULT_TTL_SECONDS, json.dumps(payload))
    return token


async def decode_access_token(token: str) -> dict[str, Any] | None:
    """토큰으로 Redis 조회. 없으면 None.

    검사 순서:
      1) Redis 키 존재 확인 (idle TTL 만료 여부)
      2) payload.abs_exp 검사 (absolute cap 초과 여부)
      3) user_min_iat sentinel 검사 (비번 변경/임시 비번 발급으로 무효화됐는지)
         어느 단계든 실패 시 키 삭제 + None 반환 → 호출자는 401 처리
      4) 통과 시 idle TTL 을 갱신 (sliding)

    abs_exp / iat 가 없는 레거시 세션은 sliding 으로만 동작 — sliding 만료가
    자연 정리하므로 별도 처리 불필요.
    """
    key = SESSION_PREFIX + token
    raw = await _redis.get(key)
    if raw is None:
        return None
    payload = json.loads(raw)

    abs_exp = payload.get("abs_exp")
    if abs_exp is not None and time.time() > abs_exp:
        # absolute cap 초과 — 즉시 폐기하고 미인증 처리.
        await _redis.delete(key)
        return None

    # 비번 변경/임시 비번 발급으로 무효화된 세션인지 확인.
    iat = payload.get("iat")
    sub = payload.get("sub")
    if iat is not None and sub:
        min_iat_raw = await _redis.get(USER_MIN_IAT_PREFIX + str(sub))
        if min_iat_raw is not None and iat < int(min_iat_raw):
            await _redis.delete(key)
            return None

    # 활성 사용자에 대해 idle TTL 연장 (sliding)
    await _redis.expire(key, DEFAULT_TTL_SECONDS)
    return payload


async def revoke_access_token(token: str) -> None:
    """로그아웃 등에서 세션 삭제."""
    await _redis.delete(SESSION_PREFIX + token)


async def invalidate_user_sessions(user_id: str) -> None:
    """해당 사용자의 모든 기존 세션을 무효화한다.

    sentinel 방식: user_min_iat:<uid> = now+1 을 absolute cap TTL 로 박는다.
    decode_access_token 이 매 요청에서 payload.iat 와 비교해 그 이전 발급
    토큰을 거부한다. now+1 을 쓰는 이유 — 무효화와 같은 초에 발급된 토큰도
    함께 거부하기 위함. sentinel 자체는 absolute TTL(예: 12h) 후 자동 소멸
    되며, 그 시점이면 무효화 대상 토큰들도 abs_exp 로 이미 다 죽었으므로
    별도 청소 불필요.
    """
    if not user_id:
        return
    key = USER_MIN_IAT_PREFIX + str(user_id)
    await _redis.setex(key, ABSOLUTE_TTL_SECONDS, str(int(time.time()) + 1))


# ---------- 임시 비밀번호 생성 ----------
# admin 발급 temp password 용 알파벳. 0/O/1/l/I 등 사람이 잘못 읽기 쉬운 글자 제외.
# admin 이 사용자에게 사내 채널로 구두/메신저로 전달하는 시나리오를 가정.
_TEMP_PW_ALPHABET = (
    "ABCDEFGHJKMNPQRSTUVWXYZ"
    "abcdefghjkmnpqrstuvwxyz"
    "23456789"
)


def generate_temp_password(length: int = 12) -> str:
    """admin 발급용 임시 비밀번호. 12자 × 54-char 알파벳 → 약 71비트 엔트로피.

    PasswordChangeRequest.new_password 의 min_length=8 을 만족하므로 사용자
    첫 로그인 직후 그대로 변경 요청에 current_password 로 사용 가능.
    """
    if length < 8:
        raise ValueError("temp password must be at least 8 chars")
    return "".join(secrets.choice(_TEMP_PW_ALPHABET) for _ in range(length))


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
