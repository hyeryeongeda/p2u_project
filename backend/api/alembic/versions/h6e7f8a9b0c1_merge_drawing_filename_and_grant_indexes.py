"""merge drawing filename and grant indexes heads

Revision ID: h6e7f8a9b0c1
Revises: g5d2e3f4a5b6, a9c4d2e1f6b8
Create Date: 2026-05-12 17:20:00.000000
"""
from typing import Sequence, Union


revision: str = "h6e7f8a9b0c1"
down_revision: Union[str, Sequence[str], None] = (
    "g5d2e3f4a5b6",
    "a9c4d2e1f6b8",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
