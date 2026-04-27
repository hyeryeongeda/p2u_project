"""add users.terms_agreed_at

Revision ID: b5e3f0a1c712
Revises: 7a2c91d4f8a1
Create Date: 2026-04-27 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b5e3f0a1c712"
down_revision: Union[str, Sequence[str], None] = "7a2c91d4f8a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 약관(이용약관 + 개인정보 수집·이용 통합) 동의 시각.
    # 동의했으면 가입 시각이 들어가고, 탈퇴 시 NULL로 스크럽.
    op.add_column(
        "users",
        sa.Column("terms_agreed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "terms_agreed_at")
