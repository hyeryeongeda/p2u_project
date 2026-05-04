"""add department parent + managers mapping + policies

Revision ID: e2b5c3d6f7a8
Revises: d1a4b2c5e6f7
Create Date: 2026-05-04 00:00:01.000000

- departments.parent_id (단일 부모 트리, ondelete SET NULL)
- department_managers (부서-매니저 다대다 매핑)
- department_policies (부서별 권한 정책)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2b5c3d6f7a8"
down_revision: Union[str, Sequence[str], None] = "d1a4b2c5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1) departments.parent_id (자기참조)
    op.add_column(
        "departments",
        sa.Column("parent_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_departments_parent_id_departments",
        source_table="departments",
        referent_table="departments",
        local_cols=["parent_id"],
        remote_cols=["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_departments_parent_id"),
        "departments",
        ["parent_id"],
        unique=False,
    )
    # 자기 자신을 부모로 지정 금지 (얕은 사이클만 차단; 깊은 사이클은 service)
    op.create_check_constraint(
        "ck_departments_parent_not_self",
        "departments",
        "parent_id IS NULL OR parent_id <> id",
    )

    # 2) department_managers (다대다)
    op.create_table(
        "department_managers",
        sa.Column("department_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("assigned_by", sa.UUID(), nullable=True),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["department_id"], ["departments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["assigned_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("department_id", "user_id"),
    )
    op.create_index(
        op.f("ix_department_managers_user_id"),
        "department_managers",
        ["user_id"],
        unique=False,
    )

    # 3) department_policies (부서별 권한 정책)
    op.create_table(
        "department_policies",
        sa.Column("department_id", sa.UUID(), nullable=False),
        sa.Column(
            "auto_approve_intra_team",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "auto_approve_cross_team",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "allow_re_request_after_reject",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "re_request_cooldown_hours",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "max_grant_duration_days", sa.Integer(), nullable=True
        ),
        sa.Column(
            "default_grant_duration_days", sa.Integer(), nullable=True
        ),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["department_id"], ["departments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("department_id"),
        sa.CheckConstraint(
            "re_request_cooldown_hours >= 0",
            name="ck_dept_policy_cooldown_nonneg",
        ),
        sa.CheckConstraint(
            "max_grant_duration_days IS NULL OR max_grant_duration_days > 0",
            name="ck_dept_policy_max_pos",
        ),
        sa.CheckConstraint(
            "default_grant_duration_days IS NULL OR default_grant_duration_days > 0",
            name="ck_dept_policy_default_pos",
        ),
    )


def downgrade() -> None:
    op.drop_table("department_policies")
    op.drop_index(
        op.f("ix_department_managers_user_id"), table_name="department_managers"
    )
    op.drop_table("department_managers")
    op.drop_constraint(
        "ck_departments_parent_not_self", "departments", type_="check"
    )
    op.drop_index(op.f("ix_departments_parent_id"), table_name="departments")
    op.drop_constraint(
        "fk_departments_parent_id_departments", "departments", type_="foreignkey"
    )
    op.drop_column("departments", "parent_id")
