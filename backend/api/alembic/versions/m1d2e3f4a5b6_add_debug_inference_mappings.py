"""add debug_inference_mappings table

Revision ID: m1d2e3f4a5b6
Revises: l0c1d2e3f4a5
Create Date: 2026-05-19 00:00:00.000000

USE_DUMMY_INFERENCE 디버그 모드용 매핑 — 도면 sha256 → 결과 JSON + 시뮬 시간.
워커는 sleep 시작 전에 sha256 으로 이 테이블을 룩업해 결과/시간을 결정한다.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "m1d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "l0c1d2e3f4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "debug_inference_mappings",
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("result_json", JSONB(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("source_path", sa.String(length=500), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("sha256"),
    )


def downgrade() -> None:
    op.drop_table("debug_inference_mappings")
