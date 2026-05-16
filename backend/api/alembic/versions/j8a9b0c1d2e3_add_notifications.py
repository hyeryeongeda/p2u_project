"""add notifications table

Revision ID: j8a9b0c1d2e3
Revises: i7f8a9b0c1d2
Create Date: 2026-05-16 00:00:00.000000

사용자 알림 저장소. 한 이벤트가 N명에게 전달되면 N행으로 fan-out 저장된다.
SSE 연결이 끊긴 동안 발생한 알림은 row 자체가 SoT 이므로 재접속 시 백필 가능.

이벤트 타입(`notification_type` enum) — 알림 본문은 클라이언트가 type+payload 로 조립:
  - drawing.completed : 도면 분석 완료 → owner 에게
  - grant.requested   : 도면 권한 요청 발생 → 해당 부서 체인 매니저들에게
  - grant.approved    : 권한 승인 (auto-approve 포함) → requester + grantee
  - grant.rejected    : 권한 거절 (사유 포함) → requester + grantee

미읽음 빠른 조회를 위해 partial 인덱스(recipient_id, created_at) WHERE NOT is_read.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "j8a9b0c1d2e3"
down_revision: Union[str, Sequence[str], None] = "i7f8a9b0c1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    notification_type = sa.Enum(
        "drawing.completed",
        "grant.requested",
        "grant.approved",
        "grant.rejected",
        name="notification_type",
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("recipient_id", sa.UUID(), nullable=False),
        sa.Column("type", notification_type, nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column(
            "is_read",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["recipient_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        op.f("ix_notifications_recipient_id"),
        "notifications",
        ["recipient_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_created_at"),
        "notifications",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_recipient_unread",
        "notifications",
        ["recipient_id", "created_at"],
        unique=False,
        postgresql_where=sa.text("is_read = false"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notifications_recipient_unread",
        table_name="notifications",
        postgresql_where=sa.text("is_read = false"),
    )
    op.drop_index(
        op.f("ix_notifications_created_at"),
        table_name="notifications",
    )
    op.drop_index(
        op.f("ix_notifications_recipient_id"),
        table_name="notifications",
    )
    op.drop_table("notifications")

    op.execute("DROP TYPE notification_type")
