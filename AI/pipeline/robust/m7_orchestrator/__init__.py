"""m7_orchestrator — v23 pipeline 의 단일 entry point.

흐름: m1_render → m2_detect → m3_connection → m4_text → m5_viz → m6_export
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import PipelineContext
from .. import (m1_render, m2_detect, m3_connection, m4_text, m5_viz, m6_export)


STAGES: list[tuple[str, Any]] = [
    ("m1_render",     m1_render),
    ("m2_detect",     m2_detect),
    ("m3_connection", m3_connection),
    ("m4_text",       m4_text),
    ("m5_viz",        m5_viz),
    ("m6_export",     m6_export),
]


def run_pipeline(args, out_dir: Path) -> PipelineContext:
    """args (argparse Namespace) + out_dir → PipelineContext (실행 후)."""
    ctx = PipelineContext(args=args, out_dir=out_dir)
    ctx.input_path = args.input if args.input else args.dxf
    ctx.dxf_path = args.dxf if args.dxf else (args.input if args.input and args.input.suffix.lower() == ".dxf" else None)
    out_dir.mkdir(parents=True, exist_ok=True)

    skip = set(getattr(args, "skip", None) or [])
    for name, module in STAGES:
        if name in skip:
            print(f"── [{name}] SKIPPED ──")
            continue
        module.run(ctx)
    return ctx
