"""add drawings.original_filename

Revision ID: a9c4d2e1f6b8
Revises: f4b1c2d3e4f5
Create Date: 2026-05-12 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a9c4d2e1f6b8"
down_revision: Union[str, Sequence[str], None] = "f4b1c2d3e4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "drawings",
        sa.Column("original_filename", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("drawings", "original_filename")
