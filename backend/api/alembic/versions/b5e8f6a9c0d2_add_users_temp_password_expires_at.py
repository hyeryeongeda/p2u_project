"""add users.temp_password_expires_at

Revision ID: b5e8f6a9c0d2
Revises: a4d7e5f8b9c1
Create Date: 2026-05-06 00:00:01.000000

admin 발급 임시 비밀번호의 만료 시각. 발급 시 now+TTL 로 셋, 사용자가 정식
비번으로 변경 성공하면 NULL. 만료 후 로그인 시도는 401 TEMP_PASSWORD_EXPIRED.

기존 행은 NULL 로 백필 (정상 비번 사용 중이라 만료 개념 없음).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b5e8f6a9c0d2"
down_revision: Union[str, Sequence[str], None] = "a4d7e5f8b9c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "temp_password_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "temp_password_expires_at")
