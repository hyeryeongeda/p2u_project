"""알림 엔드포인트.

- GET    /notifications              : 내 알림 목록 (페이지네이션, unread_only)
- GET    /notifications/unread-count : 미읽음 개수 (배지용)
- GET    /notifications/stream       : SSE 실시간 스트림 (?since= / Last-Event-ID 백필)
- PATCH  /notifications/{id}/read    : 단건 읽음 처리
- PATCH  /notifications/read-all     : 전체 읽음 처리

SSE 인증: 브라우저 EventSource 가 Authorization 헤더를 못 보내므로 프런트는
fetch + ReadableStream + Authorization 헤더로 접근한다 (또는 `@microsoft/
fetch-event-source`). 서버는 표준 Bearer dep 그대로.

백필: 클라가 끊겼다가 재접속할 때 누락분을 복구하기 위한 메커니즘.
  - Last-Event-ID 헤더: 마지막으로 받은 notification.id (UUID). 우선.
  - ?since=<ISO8601>: 그 시각 이후의 알림. fallback.

publisher 가 DB commit **이후에** publish 하므로, subscribe 후 backfill
시점을 server-now 로 잡고 그 사이 race 는 sent_ids 로 dedupe.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from database import AsyncSessionLocal, get_db
from dependencies.auth import get_current_active_user
from models.notification import Notification
from models.user import User
from schemas.notification import NotificationResponse
from services import notification_publisher
from utils.exceptions import NotFound
from utils.responses import ok

logger = logging.getLogger(__name__)

router = APIRouter()


def _serialize(n: Notification) -> dict:
    return NotificationResponse.model_validate(n).model_dump(mode="json")


# ---------- 목록 ----------
@router.get("", summary="내 알림 목록")
async def list_notifications(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    unread_only: bool = Query(False),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    base = select(Notification).where(
        Notification.recipient_id == current_user.id
    )
    if unread_only:
        base = base.where(Notification.is_read.is_(False))

    total = (
        await db.scalar(select(func.count()).select_from(base.subquery()))
    ) or 0
    rows = (
        await db.scalars(
            base.order_by(Notification.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
    ).all()
    return ok(
        {
            "items": [_serialize(n) for n in rows],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


@router.get("/unread-count", summary="미읽음 개수")
async def unread_count(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    cnt = await db.scalar(
        select(func.count(Notification.id)).where(
            Notification.recipient_id == current_user.id,
            Notification.is_read.is_(False),
        )
    )
    return ok({"unread": int(cnt or 0)})


# ---------- 읽음 처리 ----------
@router.patch("/read-all", summary="전체 읽음 처리")
async def mark_all_read(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(Notification)
        .where(
            Notification.recipient_id == current_user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    await db.commit()
    return ok({"updated": result.rowcount or 0}, message="All notifications marked as read")


@router.patch("/{notification_id}/read", summary="단건 읽음 처리")
async def mark_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    n = await db.get(Notification, notification_id)
    # 타인의 알림이면 존재 자체가 새지 않게 404 로 통일.
    if n is None or n.recipient_id != current_user.id:
        raise NotFound("Notification not found")

    if not n.is_read:
        n.is_read = True
        n.read_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(n)
    return ok(_serialize(n), message="Marked as read")


# ---------- SSE 스트림 ----------
async def _resolve_cutoff(
    user_id: uuid.UUID,
    since: datetime | None,
    last_event_id: str | None,
) -> datetime | None:
    """Last-Event-ID + ?since= 를 합쳐 backfill cutoff 결정.

    Last-Event-ID 가 우선이지만, 둘 다 있으면 더 최신 시각 사용 (역행 방지).
    Last-Event-ID 가 malformed 거나 본인 알림이 아니면 무시.
    """
    cutoff = since
    if last_event_id:
        try:
            nid = uuid.UUID(last_event_id.strip())
        except (ValueError, TypeError, AttributeError):
            return cutoff
        async with AsyncSessionLocal() as db:
            row_created = await db.scalar(
                select(Notification.created_at).where(
                    Notification.id == nid,
                    Notification.recipient_id == user_id,
                )
            )
        if row_created is not None:
            cutoff = row_created if cutoff is None else max(cutoff, row_created)
    return cutoff


@router.get("/stream", summary="알림 SSE 스트림")
async def stream(
    since: datetime | None = Query(
        None,
        description="이 시각 이후의 미수신 알림을 먼저 replay (ISO8601)",
    ),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    current_user: User = Depends(get_current_active_user),
):
    """본인 채널의 알림 실시간 스트림.

    - 30s heartbeat (`event: ping`) — proxy timeout 회피.
    - `Last-Event-ID` 또는 `?since=` 가 있으면 backfill 후 라이브.
    - publisher 가 이미 JSON 문자열로 publish 하므로 라이브 푸시는 그대로 전달,
      backfill 만 ORM → NotificationResponse 직렬화.
    """
    user_id = current_user.id
    cutoff = await _resolve_cutoff(user_id, since, last_event_id)

    async def event_gen():
        sent_ids: set[str] = set()

        subscriber = notification_publisher.subscribe_async(user_id).__aiter__()

        # backfill — subscribe 시작 이후 ~ now 사이 race 는 sent_ids 로 dedupe.
        if cutoff is not None:
            async with AsyncSessionLocal() as db:
                stmt = (
                    select(Notification)
                    .where(
                        Notification.recipient_id == user_id,
                        Notification.created_at > cutoff,
                    )
                    .order_by(Notification.created_at.asc())
                )
                rows = (await db.scalars(stmt)).all()
            for n in rows:
                data = _serialize(n)
                nid = data["id"]
                sent_ids.add(nid)
                yield {
                    "event": "notification",
                    "id": nid,
                    "data": json.dumps(data, ensure_ascii=False),
                }

        # 라이브
        try:
            async for data_str in subscriber:
                nid: str | None = None
                try:
                    parsed = json.loads(data_str)
                    nid = parsed.get("id")
                except Exception:
                    pass
                if nid and nid in sent_ids:
                    # backfill 과 publish 가 중첩된 row — 한 번만 보낸다.
                    sent_ids.discard(nid)
                    continue
                yield {
                    "event": "notification",
                    "id": nid,
                    "data": data_str,
                }
        finally:
            close = getattr(subscriber, "aclose", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    logger.debug("subscriber close error", exc_info=True)

    # ping=30: 30s 마다 keep-alive 이벤트. nginx idle timeout (60s) 보다 짧게.
    return EventSourceResponse(event_gen(), ping=30)
