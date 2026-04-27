"""drop users.employee_id

Revision ID: c8f2e9b14d3a
Revises: b5e3f0a1c712
Create Date: 2026-04-27 00:00:02.000000

사번(employee_id) 을 사용하지 않기로 결정. 사용자 식별은 login_id(이메일) 로만.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c8f2e9b14d3a"
down_revision: Union[str, Sequence[str], None] = "b5e3f0a1c712"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # partial unique index 먼저 제거
    op.drop_index(
        "ux_users_employee_id_not_null",
        table_name="users",
        postgresql_where="employee_id IS NOT NULL",
    )
    # 일반 인덱스 제거
    op.drop_index(op.f("ix_users_employee_id"), table_name="users")
    # 컬럼 제거
    op.drop_column("users", "employee_id")


def downgrade() -> None:
    """Downgrade schema."""
    # 컬럼 복구 (nullable)
    op.add_column(
        "users",
        sa.Column("employee_id", sa.String(length=100), nullable=True),
    )
    # 일반 인덱스 복구
    op.create_index(
        op.f("ix_users_employee_id"),
        "users",
        ["employee_id"],
        unique=False,
    )
    # partial unique index 복구
    op.create_index(
        "ux_users_employee_id_not_null",
        "users",
        ["employee_id"],
        unique=True,
        postgresql_where="employee_id IS NOT NULL",
    )
