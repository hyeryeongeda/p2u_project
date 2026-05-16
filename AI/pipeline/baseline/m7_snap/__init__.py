"""m7_snap — endpoint 를 symbol bbox 모서리로 흡착."""
from __future__ import annotations

from snap import snap_segments  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m7_snap] 시작 ──")
    ctx.segments, ctx.snap_stats = snap_segments(
        ctx.segments, ctx.sym_bboxes,
        snap_range=ctx.args.snap_range_px,
    )
    ctx.log["snap"] = ctx.snap_stats
    print(f"[snap] snap_a={ctx.snap_stats['n_snapped_a']} snap_b={ctx.snap_stats['n_snapped_b']}")
