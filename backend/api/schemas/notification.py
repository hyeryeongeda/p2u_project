"""Notification 스키마.

응답 모델만 정의. 생성/발화는 services/notification_service 가 담당하므로
요청 스키마는 없다 (사용자가 직접 알림을 만들지 않는다).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from models.notification import NotificationType


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: NotificationType
    payload: dict
    is_read: bool
    created_at: datetime
    read_at: datetime | None = None


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    skip: int
    limit: int


class NotificationUnreadCountResponse(BaseModel):
    unread: int


class NotificationReadAllResponse(BaseModel):
    updated: int
