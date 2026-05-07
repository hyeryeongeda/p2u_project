"""add MANAGER value to user_role enum

Revision ID: d1a4b2c5e6f7
Revises: c8f2e9b14d3a
Create Date: 2026-05-04 00:00:00.000000

부서장(팀장) 역할을 위해 user_role enum 에 MANAGER 추가.
ENGINEER 는 그대로 두고 일반 팀원으로 사용한다.
"""
from typing import Sequence, Union

from alembic import op


revision: str = "d1a4b2c5e6f7"
down_revision: Union[str, Sequence[str], None] = "c8f2e9b14d3a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Postgres 의 ALTER TYPE ... ADD VALUE 는 트랜잭션 블록 안에서 수행 가능
    # (PG 12+). 멱등성 위해 IF NOT EXISTS 사용.
    op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'MANAGER'")


def downgrade() -> None:
    # Postgres 는 enum value 제거를 직접 지원하지 않는다.
    # 안전하게 되돌리려면 type 재생성 + 컬럼 cast 가 필요해 매우 위험하므로
    # downgrade 는 의도적으로 no-op. (운영 DB 에서 ENGINEER 외 다른 데이터가
    # 이미 들어가 있을 가능성을 보존)
    pass
