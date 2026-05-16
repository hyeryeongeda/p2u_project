"""m3_connection — 연결관계 추출.

DXF 입력 또는 동반 DXF 있으면 BFS, 없으면 skeleton 기반.
ctx.preds + (ctx.dxf_path 또는 ctx.png_path) → ctx.edges
"""
from __future__ import annotations

from ..core import PipelineContext

import single_extract


def run(ctx: PipelineContext) -> None:
    print("── [m3_connection] 시작 ──")
    args = ctx.args
    if ctx.dxf_path is not None:
        ctx.edges = single_extract.extract_connections_dxf(
            ctx.dxf_path, ctx.preds, ctx.world_bbox, ctx.img_hw,
        )
        ctx.connection_mode = "dxf_bfs"
    else:
        ctx.edges = single_extract.extract_connections_skeleton(
            ctx.png_path, ctx.preds,
            threshold=args.conn_threshold, dilate_radius=args.conn_dilate,
        )
        ctx.connection_mode = "skeleton"
    ctx.log["connection"] = {"mode": ctx.connection_mode, "n_edges": len(ctx.edges)}
    print(f"[connection] mode={ctx.connection_mode}  edges={len(ctx.edges)}")
