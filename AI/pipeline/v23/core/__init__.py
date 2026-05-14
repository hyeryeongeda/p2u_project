"""v23 pipeline core — PipelineContext + helper module sys.path."""
from __future__ import annotations

import sys
from pathlib import Path

# v23 패키지 디렉토리를 sys.path 에 추가 — primitives/vec_clf/utils_v24_* 의 평탄 helper
# 모듈들이 v23/ 안에 있어서 import 가능하게 한다.
_HERE = Path(__file__).resolve().parent          # AI/pipeline/v23/core
_V23_ROOT = _HERE.parent                          # AI/pipeline/v23
if str(_V23_ROOT) not in sys.path:
    sys.path.insert(0, str(_V23_ROOT))

from .context import PipelineContext  # noqa: E402

__all__ = ["PipelineContext"]
