"""m3_collect — DXF entity 수집 (LINE/LWPOLYLINE/POLYLINE/ARC/CIRCLE)."""
from __future__ import annotations

from dxf_lines import collect_lines  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m3_collect] 시작 ──")
    ctx.raw_records = [r.to_dict() for r in collect_lines(ctx.args.dxf, ctx.info, arc_mode="jump")]
    ctx.log["lines_raw"] = len(ctx.raw_records)
    print(f"[lines] raw entities: {len(ctx.raw_records)}")
