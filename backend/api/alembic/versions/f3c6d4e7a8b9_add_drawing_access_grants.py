"""add drawing_access_grants table

Revision ID: f3c6d4e7a8b9
Revises: e2b5c3d6f7a8
Create Date: 2026-05-04 00:00:02.000000

도면 공유(권한 부여) 요청과 승인 워크플로우를 저장한다.
- 같은 부서 내 공유 → PENDING_LEAD (해당 부서 매니저 승인)
- 다른 부서 → PENDING_CHIEF (LCA 부서 매니저 승인)
- LCA 매니저가 없거나 정책으로 자동 승인이면 즉시 APPROVED
- 거부/회수 시 history 보존을 위해 partial unique 로 활성 상태만 유일성 보장
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3c6d4e7a8b9"
down_revision: Union[str, Sequence[str], None] = "e2b5c3d6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    grant_status = sa.Enum(
        "PENDING_LEAD",
        "PENDING_CHIEF",
        "APPROVED",
        "REJECTED",
        "REVOKED",
        name="drawing_grant_status",
    )
    grant_scope = sa.Enum(
        "INTRA_TEAM",
        "CROSS_TEAM",
        "OWNER_SELF",
        name="drawing_grant_scope",
    )

    op.create_table(
        "drawing_access_grants",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("drawing_id", sa.UUID(), nullable=False),
        sa.Column("grantee_user_id", sa.UUID(), nullable=False),
        sa.Column("requested_by", sa.UUID(), nullable=True),
        sa.Column("approver_user_id", sa.UUID(), nullable=True),
        sa.Column("status", grant_status, nullable=False),
        sa.Column("scope", grant_scope, nullable=False),
        sa.Column(
            "lca_department_id",
            sa.UUID(),
            nullable=True,
            comment="CROSS_TEAM 일 때 두 사용자의 LCA 부서 (승인자 판정용)",
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["drawing_id"], ["drawings.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["grantee_user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["approver_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["lca_department_id"], ["departments.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "expires_at IS NULL OR expires_at > created_at",
            name="ck_grants_expires_after_created",
        ),
    )

    # 조회용 인덱스
    op.create_index(
        op.f("ix_drawing_access_grants_drawing_id"),
        "drawing_access_grants",
        ["drawing_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_drawing_access_grants_grantee_user_id"),
        "drawing_access_grants",
        ["grantee_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_drawing_access_grants_status"),
        "drawing_access_grants",
        ["status"],
        unique=False,
    )

    # 활성 상태(중복 PENDING / 중복 APPROVED) 만 유일성. REJECTED/REVOKED 는 history.
    op.create_index(
        "ux_drawing_access_grants_active",
        "drawing_access_grants",
        ["drawing_id", "grantee_user_id"],
        unique=True,
        postgresql_where="status IN ('PENDING_LEAD','PENDING_CHIEF','APPROVED')",
    )


def downgrade() -> None:
    op.drop_index(
        "ux_drawing_access_grants_active",
        table_name="drawing_access_grants",
        postgresql_where="status IN ('PENDING_LEAD','PENDING_CHIEF','APPROVED')",
    )
    op.drop_index(
        op.f("ix_drawing_access_grants_status"),
        table_name="drawing_access_grants",
    )
    op.drop_index(
        op.f("ix_drawing_access_grants_grantee_user_id"),
        table_name="drawing_access_grants",
    )
    op.drop_index(
        op.f("ix_drawing_access_grants_drawing_id"),
        table_name="drawing_access_grants",
    )
    op.drop_table("drawing_access_grants")

    op.execute("DROP TYPE drawing_grant_scope")
    op.execute("DROP TYPE drawing_grant_status")
