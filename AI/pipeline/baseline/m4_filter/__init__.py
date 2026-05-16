"""m4_filter — layer blacklist / in_block / closed / min_length 필터링."""
from __future__ import annotations

from line_filter import filter_records  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m4_filter] 시작 ──")
    ctx.kept, ctx.fstat = filter_records(
        ctx.raw_records,
        drop_in_block=True,
        drop_closed=True,
        min_length_px=3.0,
    )
    ctx.log["lines_filtered"] = ctx.fstat
    print(f"[lines] filter: {ctx.fstat['n_in']} -> {ctx.fstat['n_out']}  drops={ctx.fstat['drops']}")
