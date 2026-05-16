"""v23 pipeline — v23-kfold TTA + Phase 3 vec_clf + 연결관계 추출.

정식 패키지 (yh-ai 패턴). m1_render~m6_export 모듈 + m7_orchestrator entry.
원본 단일 스크립트 single_extract.py 는 함수 정의로 보존 (m_X 가 wrap 호출).
"""
from __future__ import annotations

# core 가 sys.path 처리 (v23/ 안의 single_extract, primitives, vec_clf 등 평탄 import 가능)
from . import core  # noqa: F401

# stage 모듈 — orchestrator 의 sibling import 가 동작하려면 명시 로드
from . import (  # noqa: F401
    m1_render,
    m2_detect,
    m3_connection,
    m4_text,
    m5_viz,
    m6_export,
    m7_orchestrator,
)

__version__ = "0.1.0"
