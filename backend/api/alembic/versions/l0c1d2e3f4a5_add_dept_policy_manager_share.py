"""add department_policies.allow_manager_share_without_owner_consent

Revision ID: l0c1d2e3f4a5
Revises: k9b0c1d2e3f4
Create Date: 2026-05-18 00:00:00.000000

매니저가 owner 동의 없이 owner 부서 도면을 직접 공유할 수 있는지 여부.
기본 TRUE — 매니저는 부서 도면을 대신 공유할 권한을 갖는다.
FALSE 면 owner 본인만 공유 요청 가능 (이전 엄격 모드).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "l0c1d2e3f4a5"
down_revision: Union[str, Sequence[str], None] = "k9b0c1d2e3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "department_policies",
        sa.Column(
            "allow_manager_share_without_owner_consent",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "department_policies",
        "allow_manager_share_without_owner_consent",
    )
