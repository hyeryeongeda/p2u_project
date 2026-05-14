"""v22 pipeline core — PipelineContext + sys.path bootstrap."""
from __future__ import annotations

import sys
from pathlib import Path

# AI/lib/{sd, pc} 를 sys.path 에 추가 (각 m_X 모듈 import 전 1회 처리).
_HERE = Path(__file__).resolve().parent          # AI/pipeline/v22/core
_V22_ROOT = _HERE.parent                          # AI/pipeline/v22
_AI_ROOT = _V22_ROOT.parent.parent                # AI/
for _sub in ("sd", "pc"):
    _p = _AI_ROOT / "lib" / _sub
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from .context import PipelineContext  # noqa: E402

__all__ = ["PipelineContext"]
