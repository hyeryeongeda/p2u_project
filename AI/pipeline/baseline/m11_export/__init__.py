"""m11_export — graph 정리 (symbols + pipes + edges + connections) → ai.json + backend.json."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime

from ..core import PipelineContext


def _build_symbol_dicts(syms):
    out = []
    for s in syms:
        x1, y1, x2, y2 = s["bbox"]
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        w, h = x2 - x1, y2 - y1
        cname = s["class"]
        out.append({
            "id": s["id"],
            "bbox": {"xmin": x1, "ymin": y1, "xmax": x2, "ymax": y2,
                     "width": w, "height": h},
            "center": {"x": cx, "y": cy},
            "class_image": cname, "class_final": cname,
            "class_text": None,
            "class_evidence": {"detect_conf": s["conf"], "rule": "v22_yolo_dxf"},
            "category": "v22_symbol",
            "rotation": 0.0,
            "ports": [
                {"id": "p1", "pos": [cx, y1], "side": "top"},
                {"id": "p2", "pos": [x2, cy], "side": "right"},
                {"id": "p3", "pos": [cx, y2], "side": "bottom"},
                {"id": "p4", "pos": [x1, cy], "side": "left"},
            ],
            "conf": {"detect": s["conf"]},
            "source": "yolo_v22_dxf",
            "tag": None, "tag_parsed": None,
        })
    return out


def run(ctx: PipelineContext) -> None:
    print("── [m11_export] 시작 ──")
    args = ctx.args

    # group / pipe ↔ symbol 그래프 분석
    group_to_polys: dict[int, list[int]] = defaultdict(list)
    for i, g in enumerate(ctx.poly_group):
        group_to_polys[g].append(i)
    poly_to_endpoint_syms: dict[int, set] = {}
    for e in ctx.raw_edges:
        ss: set = set()
        if e["from_symbol"] is not None:
            ss.add(e["from_symbol"])
        if e["to_symbol"] is not None:
            ss.add(e["to_symbol"])
        poly_to_endpoint_syms[e["pipe_id"]] = ss
    group_syms: dict[int, set] = {}
    for g, polys in group_to_polys.items():
        ss = set()
        for pi in polys:
            ss |= poly_to_endpoint_syms.get(pi, set())
        group_syms[g] = ss

    # symbol records
    sym_records = _build_symbol_dicts(ctx.syms)
    # m11a_text 가 ctx.text_symbol_matches 를 채웠으면 각 symbol 의 tag 부착.
    matches = getattr(ctx, "text_symbol_matches", None) or {}
    if matches:
        for rec in sym_records:
            t = matches.get(rec.get("id"))
            if t:
                rec["tag"] = t
                rec["class_text"] = t
    ctx.sym_records = sym_records

    # pipes
    pipes_out = []
    for i, p in enumerate(ctx.polylines):
        pts = [[round(float(x), 1), round(float(y), 1)] for x, y in p["points_px"]]
        pipes_out.append({
            "id": f"P_{i:04d}",
            "polyline": pts,
            "length_px": p.get("length_px"),
            "group_id": int(ctx.poly_group[i]),
        })
    ctx.pipes_out = pipes_out

    # edges + connections (per-pipe)
    edges_out = []
    connections_out = []
    edge_idx = 0
    conn_idx = 0
    for e in ctx.raw_edges:
        pi = e["pipe_id"]
        from_sym = e["from_symbol"]
        to_sym = e["to_symbol"]
        from_id = f"S_{from_sym:04d}" if from_sym is not None else None
        to_id = f"S_{to_sym:04d}" if to_sym is not None else None
        polyline = pipes_out[pi]["polyline"]
        eid = f"E_{edge_idx:04d}"; edge_idx += 1
        g = ctx.poly_group[pi]
        gs = group_syms.get(g, set())
        if from_sym is not None and to_sym is not None and from_sym != to_sym:
            status = "connected"
        elif from_sym is not None or to_sym is not None:
            status = "one_dangling"
        else:
            status = "both_dangling"
        if len(gs) >= 2:
            graph_reach = "group_full"
        elif len(gs) >= 1:
            graph_reach = "group_partial"
        else:
            graph_reach = "group_orphan"
        edges_out.append({
            "id": eid,
            "from_node": from_id, "to_node": to_id,
            "a": from_id, "b": to_id,
            "from_port": e["from_port"], "to_port": e["to_port"],
            "from_dist": e["from_dist"], "to_dist": e["to_dist"],
            "via_pipe": pipes_out[pi]["id"],
            "pipe_group_id": int(g),
            "polyline": polyline,
            "status": status, "graph_reach": graph_reach,
            "direction": "undirected", "line_kind": "process",
            "via_pipe_count": 1,
            "conf": {"geometry": 0.85 if status == "connected" else 0.5},
        })
        if status == "connected":
            connections_out.append({
                "id": f"C_{conn_idx:04d}", "edge_id": eid,
                "a": from_id, "b": to_id,
                "from_port": e["from_port"], "to_port": e["to_port"],
                "direction": "undirected",
                "rule": "dxf_direct_assoc",
                "via_pipe_count": 1, "line_kind": "process",
            })
            conn_idx += 1
    ctx.edges_out = edges_out
    ctx.connections_out = connections_out

    # graph-reach connections (pipe-group 동치 클래스 안의 symbol pair)
    direct_pairs = {tuple(sorted([c["a"], c["b"]])) for c in connections_out if c["a"] and c["b"]}
    reach_pairs = set()
    reach_connections = []
    for g, gs in group_syms.items():
        if len(gs) < 2:
            continue
        gs_l = sorted(gs)
        polys_in_g = group_to_polys[g]
        for i_ in range(len(gs_l)):
            for j_ in range(i_ + 1, len(gs_l)):
                a_ix, b_ix = gs_l[i_], gs_l[j_]
                a_id = f"S_{a_ix:04d}"; b_id = f"S_{b_ix:04d}"
                key = tuple(sorted([a_id, b_id]))
                reach_pairs.add(key)
                rule = "dxf_direct_assoc" if key in direct_pairs else "dxf_graph_reach"
                reach_connections.append({
                    "id": f"R_{len(reach_connections):04d}",
                    "a": a_id, "b": b_id,
                    "rule": rule,
                    "pipe_group_id": int(g),
                    "via_pipe_count": len(polys_in_g),
                    "via_pipes": [pipes_out[pi]["id"] for pi in polys_in_g],
                    "direction": "undirected",
                    "line_kind": "process",
                })
    ctx.reach_connections = reach_connections

    n_open_ends = ctx.chain_out["stats"]["n_endpoint"]
    n_junctions = ctx.chain_out["stats"]["n_junction"]
    n_orphan_pipes = sum(1 for g, syms_g in group_syms.items() if len(syms_g) == 0
                         for _ in group_to_polys[g])

    metadata = {
        "sourceFile": str(args.dxf),
        "parseDate": datetime.now().isoformat(),
        "drawingExtents": {"x": 0, "y": 0, "width": ctx.W, "height": ctx.H},
        "drawingROI": {"x0": 0, "y0": 0, "x1": ctx.W, "y1": ctx.H},
        "totals": {
            "symbols": len(ctx.syms),
            "pipes": len(pipes_out),
            "texts": len(getattr(ctx, "texts", []) or []),
            "matched_tags": len(getattr(ctx, "text_symbol_matches", {}) or {}),
            "edges": len(edges_out),
            "connections": len(reach_connections),
            "direct_connections": len(connections_out),
            "junctions": n_junctions,
            "open_ends": n_open_ends,
            "orphanPipes": n_orphan_pipes,
            "pipe_groups": ctx.pu["n_groups"],
            "graph_reach_pairs": len(reach_pairs),
            "graph_reach_full": sum(1 for e in edges_out if e["graph_reach"] == "group_full"),
            "graph_reach_partial": sum(1 for e in edges_out if e["graph_reach"] == "group_partial"),
            "graph_reach_orphan": sum(1 for e in edges_out if e["graph_reach"] == "group_orphan"),
        },
        "model": str(args.weights),
        "render": {
            "target_height_in": args.render_height_in,
            "dpi": args.render_dpi,
            "image_size_px": [ctx.W, ctx.H],
            "dxf_bbox": list(ctx.info.bbox_dxf),
        },
    }

    ai = {
        "schemaVersion": "v22-dxf-extract-1.2",   # 1.1 → 1.2: texts 추가
        "metadata": metadata,
        "symbols": sym_records,
        "edges": edges_out,
        "connections": reach_connections,
        "direct_connections": connections_out,
        "pipes": pipes_out,
        "texts": [
            {
                "id": f"T_{i:04d}",
                "text": t["text"],
                "bbox_px": t["bbox_px"],
                "world_bbox": t.get("world_bbox"),
                "world_height": t.get("world_height"),
                "matched_symbol_id": next(
                    (sid for sid, txt in (getattr(ctx, "text_symbol_matches", {}) or {}).items()
                     if txt == t["text"]),
                    None,
                ),
            }
            for i, t in enumerate(getattr(ctx, "texts", []) or [])
        ],
        "warnings": [],
    }
    ctx.result = ai
    (ctx.out_dir / "ai.json").write_text(json.dumps(ai, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] ai.json -> {ctx.out_dir / 'ai.json'}")
    print(f"[totals] symbols={len(ctx.syms)}  pipes={len(pipes_out)}  "
          f"edges={len(edges_out)}  connections={len(reach_connections)} "
          f"(direct={len(connections_out)}, reach_pairs={len(reach_pairs)})  "
          f"junctions={n_junctions}  open_ends={n_open_ends}  "
          f"groups={ctx.pu['n_groups']}  orphans={n_orphan_pipes}")

    # graph.json (DiagramScene contract — ai_graph_schema.md 준수)
    nodes_be = []
    for s in sym_records:
        bb = s["bbox"]
        nodes_be.append({
            "node_id": s["id"], "type": "symbol",
            "bbox_px": [bb["xmin"], bb["ymin"], bb["xmax"], bb["ymax"]],
            "class_final": s["class_final"],
            "category": "OTHER",   # v22는 fine_class 분류 없음 — FE alias mapper가 class_final로 처리
            "essential": False,    # v22는 PALETTE10 분류 없음
            "tag": s.get("tag"),
        })
    edges_be = []
    for e in edges_out:
        edges_be.append({
            "edge_id": e["id"], "type": "pipe",
            "polyline_px": e["polyline"],
            "from_node": e["from_node"], "to_node": e["to_node"],
            "status": e["status"],
            "group_status": e["graph_reach"],  # graph_reach → group_status (스키마 합의)
            "pipe_group_id": e["pipe_group_id"],
        })
    groups_be = []
    for g, polys in group_to_polys.items():
        gs = group_syms.get(g, set())
        if len(gs) >= 2:
            stat = "group_full"
        elif len(gs) >= 1:
            stat = "group_partial"
        else:
            stat = "group_orphan"
        groups_be.append({
            "group_id": int(g), "status": stat,
            "n_pipes": len(polys), "n_symbols": len(gs),
            "pipe_ids": [pipes_out[i]["id"] for i in polys],
            "symbol_ids": [f"S_{si:04d}" for si in sorted(gs)],
        })
    graph = {
        "image_size_px": [ctx.W, ctx.H],
        "image_path": ctx.png_path.name,
        "scene": {"width": ctx.W, "height": ctx.H},
        "dxf_bbox": list(ctx.info.bbox_dxf),
        "n_nodes": len(nodes_be), "n_edges": len(edges_be), "n_groups": len(groups_be),
        "nodes": nodes_be, "edges": edges_be, "groups": groups_be,
        "stats": metadata["totals"],
    }
    ctx.backend_result = graph
    (ctx.out_dir / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] graph.json -> {ctx.out_dir / 'graph.json'}")
