"""m6_export — graph.json 작성 (ai_graph_schema.md 준수 + v23 native ai.json)."""
from __future__ import annotations

import json
from datetime import datetime

from ..core import PipelineContext


def _cls_to_category(cls: str) -> str:
    c = (cls or "").lower()
    if "valve" in c:                          return "VALVE"
    if "pump" in c:                           return "PUMP"
    if "tank" in c:                           return "TANK"
    if any(k in c for k in ("sensor", "instrument", "gauge", "transmitter")):
                                              return "INSTRUMENT"
    if any(k in c for k in ("filter", "heater", "equipment")):
                                              return "EQUIPMENT"
    return "OTHER"


def run(ctx: PipelineContext) -> None:
    print("── [m6_export] 시작 ──")
    H, W = ctx.img_hw

    # v23 native 포맷 보존 (디버깅용)
    ai = {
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
    (ctx.out_dir / "ai.json").write_text(json.dumps(ai, ensure_ascii=False, indent=2), encoding="utf-8")

    # ai_graph_schema.md 준수 graph.json
    tags_dict = ctx.tags if isinstance(ctx.tags, dict) else {}

    nodes = []
    for s in ctx.preds:
        sid = s["id"]
        nodes.append({
            "node_id": f"sym_{sid}",
            "type": "symbol",
            "bbox_px": s["bbox"],
            "class_final": s.get("cls"),
            "category": _cls_to_category(s.get("cls", "")),
            "essential": False,    # v23는 PALETTE10 분류 없음
            "tag": tags_dict.get(sid),
        })

    edges = []
    for i, e in enumerate(ctx.edges):
        from_id = e.get("from")
        to_id   = e.get("to")
        status  = "connected" if (from_id is not None and to_id is not None) else "both_dangling"
        edges.append({
            "edge_id": f"pipe_{i}",
            "type": "pipe",
            # v23는 polyline 추적 없음 — FE가 from/to node 중심점 fallback으로 직선 처리
            "polyline_px": [],
            "from_node": f"sym_{from_id}" if from_id is not None else None,
            "to_node":   f"sym_{to_id}"   if to_id   is not None else None,
            "status": status,
            "group_status": "group_full" if status == "connected" else "group_orphan",
            "pipe_group_id": None,
            "logical_group_id": None,
        })

    graph = {
        "image_size_px": [W, H],
        "image_path": ctx.png_path.name if ctx.png_path else "",
        "scene": {"width": W, "height": H},
        "dxf_bbox": list(ctx.world_bbox) if ctx.world_bbox else None,
        "nodes": nodes,
        "edges": edges,
        "groups": [],  # v23는 union-find 그룹 없음
        "n_nodes": len(nodes),
        "n_edges": len(edges),
        "n_groups": 0,
        "stats": ai["metadata"]["totals"],
    }

    ctx.graph = graph
    ctx.graph_path = ctx.out_dir / "graph.json"
    ctx.graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.log["export"] = {"graph_path": str(ctx.graph_path)}
    print(f"[export] graph.json -> {ctx.graph_path}")
    print(f"[export] ai.json   -> {ctx.out_dir / 'ai.json'}")
    print(f"[totals] symbols={len(ctx.preds)}  edges={len(ctx.edges)}  tags={len(ctx.tags)}")
