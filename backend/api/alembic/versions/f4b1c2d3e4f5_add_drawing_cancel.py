"""add CANCELED to drawing_status enum + drawings.celery_task_id

Revision ID: f4b1c2d3e4f5
Revises: e3a8c1f2b9d4
Create Date: 2026-05-12 00:00:00.000000

분석 취소(/cancel) + 강제 삭제(?force=true) 를 지원하기 위한 스키마 변경.
- drawing_status enum 에 CANCELED 추가 (worker revoke 후 도면 상태 표시)
- drawings.celery_task_id 컬럼 추가 (cancel 시 Celery AsyncResult.revoke 대상)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f4b1c2d3e4f5"
down_revision: Union[str, Sequence[str], None] = "e3a8c1f2b9d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PostgreSQL ENUM 에 값 추가는 ALTER TYPE ... ADD VALUE.
    # 트랜잭션 안에서 추가한 enum 값은 같은 트랜잭션 안에서 사용할 수 없으므로
    # autocommit_block 으로 분리한다.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE drawing_status ADD VALUE IF NOT EXISTS 'CANCELED'")

    op.add_column(
        "drawings",
        sa.Column("celery_task_id", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("drawings", "celery_task_id")
    # PostgreSQL 은 enum value 제거를 직접 지원하지 않음.
    # downgrade 시 enum 재생성이 필요하다면 별도 데이터 마이그레이션이 선행되어야 한다.
