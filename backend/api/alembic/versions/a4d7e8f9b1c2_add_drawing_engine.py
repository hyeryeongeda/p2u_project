"""add drawings.engine column

Revision ID: a4d7e8f9b1c2
Revises: b5e8f6a9c0d2
Create Date: 2026-05-06 00:00:00.000000

다중 추론 모델 (v21 raster pipeline / pid DXF vector pipeline / ...) 지원을 위해
drawings 테이블에 engine 식별자 컬럼 추가. NULL 이면 dispatcher 가 DEFAULT_ENGINE
(v21) 으로 동작 → 기존 row 무중단.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4d7e8f9b1c2"
down_revision: Union[str, Sequence[str], None] = "b5e8f6a9c0d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "drawings",
        sa.Column("engine", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("drawings", "engine")
