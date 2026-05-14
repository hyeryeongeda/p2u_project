"""m12_orchestrator — v22 pipeline 의 단일 entry point.

흐름:
    m1_render → m2_yolo → m3_collect → m4_filter → m5_mask → m6_cross_split
    → m7_snap → m8_chain → m9_union → m10_assoc → m11_export

각 m_X 가 PipelineContext 받아서 자기 출력 필드를 갱신. orchestrator 는 단순히
순차 실행 + skip 옵션 처리.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import PipelineContext
from .. import (
    m1_render, m2_yolo, m3_collect, m4_filter, m5_mask, m6_cross_split,
    m7_snap, m8_chain, m9_union, m10_assoc, m11_export,
)


# stage 실행 순서 — 각 (name, module) tuple
STAGES: list[tuple[str, Any]] = [
    ("m1_render",      m1_render),
    ("m2_yolo",        m2_yolo),
    ("m3_collect",     m3_collect),
    ("m4_filter",      m4_filter),
    ("m5_mask",        m5_mask),
    ("m6_cross_split", m6_cross_split),
    ("m7_snap",        m7_snap),
    ("m8_chain",       m8_chain),
    ("m9_union",       m9_union),
    ("m10_assoc",      m10_assoc),
    ("m11_export",     m11_export),
]


def run_pipeline(args, out_dir: Path) -> PipelineContext:
    """args (argparse Namespace) + out_dir → PipelineContext (실행 후)."""
    ctx = PipelineContext(args=args, out_dir=out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    skip = set(getattr(args, "skip", None) or [])
    for name, module in STAGES:
        if name in skip:
            print(f"── [{name}] SKIPPED ──")
            continue
        module.run(ctx)
    return ctx
