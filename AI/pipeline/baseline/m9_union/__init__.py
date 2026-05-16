"""m9_union — pipe-pipe union-find (endpoint share / T-junction / open-end continuation)."""
from __future__ import annotations

from pipe_union import union_polylines  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m9_union] 시작 ──")
    args = ctx.args
    ctx.pu = union_polylines(
        ctx.polylines,
        eps_endpoint=args.union_eps_endpoint,
        t_thr_px=args.union_t_thr_px,
        open_end_eps=args.union_open_end_eps,
    )
    ctx.poly_group = ctx.pu["polyline_pipe_group"]
    ctx.log["pipe_union"] = ctx.pu["stats"]
    print(f"[union] groups={ctx.pu['n_groups']}  "
          f"endpoint_unions={ctx.pu['stats']['n_endpoint_unions']}  "
          f"t_unions={ctx.pu['stats']['n_t_unions']}  "
          f"open_end_unions={ctx.pu['stats']['n_open_end_unions']}")
