"""add department_policies.share_mode

Revision ID: c9e1a2f3b4d5
Revises: a4d7e8f9b1c2
Create Date: 2026-05-07 00:00:00.000000

부서 권한 정책에 도면 공유 단위(INDIVIDUAL/TEAM)를 추가한다.

- INDIVIDUAL : grantee_user_id 로 1:1 공유 (기본; 기존 동작)
- TEAM       : owner 부서 ACTIVE 멤버 전원 일괄 공유

기존 row 는 server_default 'INDIVIDUAL' 로 채워져 동작 변경 없음.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c9e1a2f3b4d5"
down_revision: Union[str, Sequence[str], None] = "a4d7e8f9b1c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    share_mode = sa.Enum("INDIVIDUAL", "TEAM", name="drawing_share_mode")
    share_mode.create(op.get_bind(), checkfirst=True)

    op.add_column(
        "department_policies",
        sa.Column(
            "share_mode",
            share_mode,
            server_default="INDIVIDUAL",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("department_policies", "share_mode")
    op.execute("DROP TYPE drawing_share_mode")
