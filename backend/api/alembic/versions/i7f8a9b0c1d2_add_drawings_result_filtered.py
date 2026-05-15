"""add drawings.result_filtered (JSONB)

Revision ID: i7f8a9b0c1d2
Revises: h6e7f8a9b0c1
Create Date: 2026-05-15 00:00:00.000000

프론트 10-class 화이트리스트 필터를 적용한 결과 캐시.
첫 조회 시 lazy 생성 → 이후 호출은 컬럼 값 직접 반환 (filter 재실행 없음).
새 분석 실행/완료 시 NULL 로 invalidate.

원본 `result` 와 분리해 보관:
    - result          : 엔진 원본 (필터 미적용, /result/raw 응답)
    - result_filtered : 10-class 필터링본 (/result 응답, 캐시)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "i7f8a9b0c1d2"
down_revision: Union[str, Sequence[str], None] = "h6e7f8a9b0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "drawings",
        sa.Column("result_filtered", JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("drawings", "result_filtered")
