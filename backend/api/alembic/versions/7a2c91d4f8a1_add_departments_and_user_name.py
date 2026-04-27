"""add departments table + users.name + users.department_id

Revision ID: 7a2c91d4f8a1
Revises: 95ed04f04a5f
Create Date: 2026-04-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7a2c91d4f8a1"
down_revision: Union[str, Sequence[str], None] = "95ed04f04a5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1) departments 테이블 생성
    op.create_table(
        "departments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ux_departments_name", "departments", ["name"], unique=True)
    op.create_index(
        "ux_departments_code_not_null",
        "departments",
        ["code"],
        unique=True,
        postgresql_where="code IS NOT NULL",
    )

    # 2) users.name (성함, 탈퇴 시 NULL)
    op.add_column(
        "users",
        sa.Column("name", sa.String(length=100), nullable=True),
    )

    # 3) users.department_id (FK → departments.id, ondelete SET NULL)
    op.add_column(
        "users",
        sa.Column("department_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_users_department_id_departments",
        source_table="users",
        referent_table="departments",
        local_cols=["department_id"],
        remote_cols=["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_users_department_id"),
        "users",
        ["department_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    # users 컬럼/제약 제거
    op.drop_index(op.f("ix_users_department_id"), table_name="users")
    op.drop_constraint(
        "fk_users_department_id_departments", "users", type_="foreignkey"
    )
    op.drop_column("users", "department_id")
    op.drop_column("users", "name")

    # departments 테이블 제거
    op.drop_index(
        "ux_departments_code_not_null",
        table_name="departments",
        postgresql_where="code IS NOT NULL",
    )
    op.drop_index("ux_departments_name", table_name="departments")
    op.drop_table("departments")
