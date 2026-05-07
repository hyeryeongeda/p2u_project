"""drop departments.code

Revision ID: d2f3a4b5c6e7
Revises: c9e1a2f3b4d5
Create Date: 2026-05-07 00:00:01.000000

부서 코드 컬럼 제거. 비즈니스 로직 어디에서도 의존하지 않고 표시용으로만
쓰이던 필드라 정리. 기존 데이터는 영구 삭제됨 (downgrade 시 컬럼은 복구되나
값은 NULL).

선후 순서:
  1) ux_departments_code_not_null partial unique index drop
  2) code 컬럼 drop
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2f3a4b5c6e7"
down_revision: Union[str, Sequence[str], None] = "c9e1a2f3b4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index(
        "ux_departments_code_not_null",
        table_name="departments",
        postgresql_where="code IS NOT NULL",
    )
    op.drop_column("departments", "code")


def downgrade() -> None:
    op.add_column(
        "departments",
        sa.Column("code", sa.String(length=50), nullable=True),
    )
    op.create_index(
        "ux_departments_code_not_null",
        "departments",
        ["code"],
        unique=True,
        postgresql_where="code IS NOT NULL",
    )
