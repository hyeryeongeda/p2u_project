"""normalize drawings.engine legacy values

Revision ID: j8a9b0c1d2e3
Revises: i7f8a9b0c1d2
Create Date: 2026-05-17 00:00:00.000000

엔진 식별자가 옛 이름 (v21/pid/v22/v23/yh) 으로 저장된 row 를 신 이름
(precision/baseline/robust/strict) 으로 일괄 갱신.

배경: ml/engines/__init__.py 의 REGISTRY 가 precision/baseline/robust/strict/omni
다섯 이름만 받고, resolve_engine_name 은 그 외 값에 ValueError 를 raise.
옛 dispatcher 시절 (v21 default) row 가 운영 DB 에 남아있으면 analysis 실행
시점에 500 으로 떨어짐. 본 migration 이 그 mismatch 를 사전 해소.

매핑:
    v21, pid → precision   (PID DXF vector 파이프라인이 v21 raster 를 대체)
    v22      → baseline
    v23      → robust
    yh       → strict
    NULL     → 그대로 (dispatcher 에서 DEFAULT_ENGINE 사용)
"""
from typing import Sequence, Union

from alembic import op


revision: str = "j8a9b0c1d2e3"
down_revision: Union[str, Sequence[str], None] = "i7f8a9b0c1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE drawings SET engine = 'precision' WHERE engine IN ('v21', 'pid')")
    op.execute("UPDATE drawings SET engine = 'baseline'  WHERE engine = 'v22'")
    op.execute("UPDATE drawings SET engine = 'robust'    WHERE engine = 'v23'")
    op.execute("UPDATE drawings SET engine = 'strict'    WHERE engine = 'yh'")


def downgrade() -> None:
    # precision 은 v21/pid 둘 다 흡수했기 때문에 row 단위 역매핑 불가 (lossy).
    # 운영 정합성상 다시 옛 이름으로 돌릴 일도 없으므로 no-op.
    pass
