"""m6_cross_split — strict interior intersection 에서 segment 분할 (T-junction)."""
from __future__ import annotations

from cross_intersect import split_segments_at_intersections  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m6_cross_split] 시작 ──")
    ctx.segments, ctx.ci_stats = split_segments_at_intersections(ctx.segments)
    ctx.log["after_cross_split"] = {"n": len(ctx.segments), "stats": ctx.ci_stats}
    print(f"[cross] split -> {len(ctx.segments)}  stats={ctx.ci_stats}")
