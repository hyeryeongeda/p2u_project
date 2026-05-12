"""add performance indexes on drawing_access_grants

Revision ID: g5d2e3f4a5b6
Revises: f4b1c2d3e4f5
Create Date: 2026-05-12 00:00:01.000000

list_incoming: lca_department_id 필터 시 풀 테이블 스캔 제거.
list_outgoing: requested_by 필터 시 풀 테이블 스캔 제거.
"""
from typing import Sequence, Union

from alembic import op


revision: str = "g5d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "f4b1c2d3e4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        op.f("ix_drawing_access_grants_lca_department_id"),
        "drawing_access_grants",
        ["lca_department_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_drawing_access_grants_requested_by"),
        "drawing_access_grants",
        ["requested_by"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_drawing_access_grants_requested_by"),
        table_name="drawing_access_grants",
    )
    op.drop_index(
        op.f("ix_drawing_access_grants_lca_department_id"),
        table_name="drawing_access_grants",
    )
