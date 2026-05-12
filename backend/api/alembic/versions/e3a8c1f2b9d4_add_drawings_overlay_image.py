"""add drawings.overlay_image (BYTEA)

Revision ID: e3a8c1f2b9d4
Revises: d2f3a4b5c6e7
Create Date: 2026-05-11 00:00:00.000000

원본 도면 + 분석 결과(nodes/edges) 를 합성한 오버레이 JPG 를 DB 에 보관.
파일시스템 캐시(`RESULT_DIR/{id}_overlay.jpg`) 와 dual-write:
    - DB 가 source of truth — 컨테이너 교체/디스크 손실에도 살아남음
    - 파일은 정적 서빙용 캐시 — 없으면 DB 에서 materialize

result JSONB 와 동일한 패턴. NULL 이면 아직 생성 안 됨 (lazy on first request).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3a8c1f2b9d4"
down_revision: Union[str, Sequence[str], None] = "d2f3a4b5c6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "drawings",
        sa.Column("overlay_image", sa.LargeBinary(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("drawings", "overlay_image")
