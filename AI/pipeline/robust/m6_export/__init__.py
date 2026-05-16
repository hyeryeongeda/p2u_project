"""m6_export — graph.json 작성 (symbols + edges + tags + meta)."""
from __future__ import annotations

import json
from datetime import datetime

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m6_export] 시작 ──")
    H, W = ctx.img_hw

    graph = {
        "schema_version": "v23-extract-0.1",
        "metadata": {
            "input": str(ctx.input_path),
            "dxf": str(ctx.dxf_path) if ctx.dxf_path else None,
            "parseDate": datetime.now().isoformat(),
            "image_size_px": [W, H],
            "world_bbox": list(ctx.world_bbox) if ctx.world_bbox else None,
            "connection_mode": ctx.connection_mode,
            "totals": {
                "symbols": len(ctx.preds),
                "edges": len(ctx.edges),
                "tags": len(ctx.tags),
            },
        },
        "symbols": ctx.preds,
        "edges": ctx.edges,
        "tags": ctx.tags,
    }
    ctx.graph = graph
    ctx.graph_path = ctx.out_dir / "graph.json"
    ctx.graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.log["export"] = {"graph_path": str(ctx.graph_path)}
    print(f"[export] -> {ctx.graph_path}")
    print(f"[totals] symbols={len(ctx.preds)}  edges={len(ctx.edges)}  tags={len(ctx.tags)}")
