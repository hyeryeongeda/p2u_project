"""알림 생성 + publish 서비스.

흐름:
  caller → create_async/create_sync(recipients, type, payload)
        → recipient dedupe + self-exclude
        → Notification row N개 INSERT + commit
        → publish loop (실패해도 row 는 commit 됨 — 백필로 복구)

호출자 (예: access_grant_service, tasks/inference) 는 비즈니스 트랜잭션
**commit 직후** 본 서비스를 호출한다. 본 서비스가 자체적으로 commit 하므로
호출자 트랜잭션과 분리된다 (알림 실패가 도메인 변경을 롤백시키지 않음).

payload 는 **알림 시점 스냅샷** — 이후 grant 가 취소되거나 user 가 rename
돼도 알림 본문은 안정. 호출자는 user 이름·도면 번호 등을 미리 풀어 넘긴다.
"""
from __future__ import annotations

import logging
import uuid
from typing import Iterable

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from models.notification import Notification, NotificationType
from services import notification_publisher

logger = logging.getLogger(__name__)


def _normalize_recipients(
    recipients: Iterable[uuid.UUID | None],
    exclude: uuid.UUID | None,
) -> list[uuid.UUID]:
    """None 제거 + 중복 dedupe + 본인 제외. 순서는 입력 순 유지."""
    seen: set[uuid.UUID] = set()
    out: list[uuid.UUID] = []
    for r in recipients:
        if r is None:
            continue
        if exclude is not None and r == exclude:
            continue
        if r in seen:
            continue
        seen.add(r)
        out.append(r)
    return out


def _to_message(n: Notification) -> dict:
    """publish 용 / SSE data 용 직렬화 한 곳. response 스키마와 키 일치.

    NotificationResponse 와 동일한 필드 집합 — 프런트가 같은 객체를 SSE
    이벤트와 REST 응답 양쪽에서 받게 된다.
    """
    return {
        "id": str(n.id),
        "type": n.type.value,
        "payload": n.payload,
        "is_read": n.is_read,
        "created_at": n.created_at.isoformat() if n.created_at else None,
        "read_at": n.read_at.isoformat() if n.read_at else None,
    }


# ---------- async (FastAPI 런타임) ----------
async def create_async(
    db: AsyncSession,
    *,
    recipients: Iterable[uuid.UUID | None],
    type: NotificationType,
    payload: dict,
    exclude_user_id: uuid.UUID | None = None,
) -> list[Notification]:
    """N명에게 같은 type/payload 의 알림을 fan-out 생성 + publish.

    동일 트랜잭션에서 N행 INSERT 후 한 번 commit. 그 후 행마다 publish.
    publish 가 실패해도 row 는 영속화돼 있어 클라가 reconnect 시 백필로 받음.
    """
    targets = _normalize_recipients(recipients, exclude_user_id)
    if not targets:
        return []

    rows = [
        Notification(recipient_id=rid, type=type, payload=payload)
        for rid in targets
    ]
    db.add_all(rows)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    for n in rows:
        await db.refresh(n)
        await notification_publisher.publish_async(n.recipient_id, _to_message(n))
    return rows


# ---------- sync (Celery worker) ----------
def create_sync(
    db: Session,
    *,
    recipients: Iterable[uuid.UUID | None],
    type: NotificationType,
    payload: dict,
    exclude_user_id: uuid.UUID | None = None,
) -> list[Notification]:
    """create_async 의 sync 버전. Celery worker 내부에서 호출."""
    targets = _normalize_recipients(recipients, exclude_user_id)
    if not targets:
        return []

    rows = [
        Notification(recipient_id=rid, type=type, payload=payload)
        for rid in targets
    ]
    db.add_all(rows)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    for n in rows:
        db.refresh(n)
        notification_publisher.publish_sync(n.recipient_id, _to_message(n))
    return rows
