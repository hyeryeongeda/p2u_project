"""add users.must_change_password

Revision ID: a4d7e5f8b9c1
Revises: f3c6d4e7a8b9
Create Date: 2026-05-06 00:00:00.000000

admin 이 임시 비번을 발급(POST /admin/users/{id}/password-reset)하면 True 로
설정된다. 사용자가 /users/me/password 로 변경 성공 시 False 로 해제.
클라이언트는 로그인 응답의 must_change_password 를 보고 강제 변경 화면으로
라우팅한다.

기존 행은 server_default 'false' 로 안전하게 백필된다.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4d7e5f8b9c1"
down_revision: Union[str, Sequence[str], None] = "f3c6d4e7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
