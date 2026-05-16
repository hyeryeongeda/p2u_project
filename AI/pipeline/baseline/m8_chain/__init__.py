"""m8_chain — endpoint chaining → polylines + node graph."""
from __future__ import annotations

from endpoint_graph import chain_segments  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m8_chain] 시작 ──")
    ctx.chain_out = chain_segments(ctx.segments, eps_px=ctx.args.chain_eps_px)
    ctx.polylines = ctx.chain_out["polylines"]
    ctx.log["chain"] = ctx.chain_out["stats"]
    print(f"[chain] polylines={len(ctx.polylines)}  "
          f"junctions={ctx.chain_out['stats']['n_junction']}  "
          f"open_ends={ctx.chain_out['stats']['n_endpoint']}")
