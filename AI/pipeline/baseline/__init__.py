"""v22 pipeline — DXF-native pipe/connection extraction.

정식 패키지 (yh-ai 패턴). m1_render~m11_export 모듈 + m12_orchestrator entry.
원본 단일 스크립트 extract.py 는 보존 (deprecated, 참고용).

sub-package 명시 import: m12_orchestrator 가 `from .. import (m1_render, ...)` 로
sibling 모듈을 가져오려면 이 __init__.py 가 먼저 sub-package 들을 로드해 둬야 한다.
"""
from __future__ import annotations

# core 가 sys.path 처리 (AI/lib/sd, pc) — m_X 모듈들이 import 되기 전에 먼저 로드
from . import core  # noqa: F401

# stage 모듈 — orchestrator 의 `from .. import (m1_render, ...)` 가 동작하려면 명시 로드
from . import (  # noqa: F401
    m1_render,
    m2_yolo,
    m3_collect,
    m4_filter,
    m5_mask,
    m6_cross_split,
    m7_snap,
    m8_chain,
    m9_union,
    m10_assoc,
    m11_export,
    m12_orchestrator,
)

__version__ = "0.1.0"
