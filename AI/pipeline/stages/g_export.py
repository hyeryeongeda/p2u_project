"""Stage G — 최종 단일 graph.json + overlay PNG.

E (pipe) 의 graph 구조 + F (classify) 의 분류 결과 합쳐서 단일 출력.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..lib.common.io import save_json, StageTimer

Image.MAX_IMAGE_PIXELS = None

FE_COLORS = {
    "VALVE":      (50, 120, 220),
    "INSTRUMENT": (40, 170, 60),
    "FITTING":    (240, 140, 30),
    "EQUIPMENT":  (220, 30, 30),
    "TANK":       (160, 60, 200),
    "PUMP":       (255, 100, 0),
    "OTHER":      (140, 140, 140),
}
TEXT_SYM_COLORS = {
    "EXHAUST":     (0, 180, 180),
    "DRAIN_INLET": (90, 60, 180),
    "AIR_PIPE":    (180, 180, 60),
    "CHEMICAL":    (220, 60, 140),
}
GROUP_COLORS = {
    "group_full":         (40, 170, 60),
    "group_full_labeled": (0, 180, 200),
    "group_partial":      (255, 200, 0),
    "group_orphan":       (220, 30, 30),
}


def _font(size: int):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _build_graph(pipe_out: dict, classify_out: dict) -> dict:
    """E + F → 단일 graph dict (nodes + edges + groups)."""
    classify_records = classify_out["records"]
    polylines = pipe_out["polylines"]
    assoc_edges = {e["pipe_id"]: e for e in pipe_out["assoc_edges"]}
    poly_status = pipe_out["polyline_status"]
    poly_pipe_group = pipe_out["polyline_pipe_group"]
    group_syms = pipe_out["group_symbols"]

    # nodes: classify records 그대로
    sym_to_groups: dict = {}
    for g, syms in group_syms.items():
        for sid in syms:
            sym_to_groups.setdefault(sid, set()).add(int(g) if isinstance(g, (int, str)) else g)

    nodes = []
    for r in classify_records:
        n = dict(r)  # shallow copy
        # symbol 노드만 pipe_groups 부착
        if r["type"] == "symbol" and r.get("box_id") is not None:
            n["pipe_groups"] = sorted(sym_to_groups.get(r["box_id"], set()))
        else:
            n["pipe_groups"] = []
        # category = fe_category (FE 가 보는)
        n["category"] = r["fe_category"]
        n["category_conf"] = r["fine_conf"]
        n["tag"] = r.get("matched_tag_text")
        nodes.append(n)

    # edges: pipes
    edges = []
    for i, p in enumerate(polylines):
        a = assoc_edges.get(i, {})
        from_sym = a.get("from_symbol")
        to_sym = a.get("to_symbol")
        if from_sym is not None and to_sym is not None:
            status = "self_loop" if from_sym == to_sym else "connected"
        elif from_sym is None and to_sym is None:
            status = "both_dangling"
        else:
            status = "one_dangling"
        edges.append({
            "edge_id": f"pipe_{i}", "type": "pipe",
            "polyline_px": p["points_px"],
            "length_px": p.get("length_px"),
            "from_node": f"sym_{from_sym}" if from_sym is not None else None,
            "to_node":   f"sym_{to_sym}"   if to_sym   is not None else None,
            "status": status,
            "pipe_group_id": poly_pipe_group[i] if i < len(poly_pipe_group) else None,
            "group_status": poly_status[i] if i < len(poly_status) else None,
        })

    # groups
    groups_export = []
    for g, syms in group_syms.items():
        ng = int(g) if isinstance(g, (int, str)) else g
        groups_export.append({
            "group_id": ng,
            "n_symbols": len(syms),
            "symbol_ids": [f"sym_{s}" for s in sorted(syms)],
        })

    return {"nodes": nodes, "edges": edges, "groups": groups_export,
            "n_nodes": len(nodes), "n_edges": len(edges), "n_groups": len(groups_export)}


def _draw_overlay(graph: dict, out_path: Path, full_classify_png: Path,
                  font_size: int = 12) -> None:
    img = Image.open(full_classify_png).convert("RGB")
    drawer = ImageDraw.Draw(img)
    font = _font(font_size)

    # 1) 파이프 (배경)
    order = ["group_full", "group_full_labeled", "group_partial", "group_orphan"]
    for st in order:
        color = GROUP_COLORS.get(st, (180, 180, 180))
        for e in graph["edges"]:
            if e["type"] != "pipe" or e["group_status"] != st:
                continue
            poly = e["polyline_px"]
            if len(poly) < 2:
                continue
            for i in range(len(poly) - 1):
                x1, y1 = poly[i]; x2, y2 = poly[i+1]
                drawer.line([(x1, y1), (x2, y2)], fill=color, width=3)

    # 2) 노드
    for n in graph["nodes"]:
        b = n.get("bbox_px")
        if not b: continue
        ntype = n.get("type", "symbol")
        fe = n.get("category", "OTHER")
        fine = n.get("fine_class")
        ess = n.get("essential", False) or (ntype == "symbol" and n.get("v3_is_valve"))
        is_valve = n.get("v3_is_valve", False)

        if ntype == "symbol":
            color = FE_COLORS.get(fe, FE_COLORS["OTHER"])
            width = 4 if ess and is_valve else (3 if ess else 1)
            drawer.rectangle(b, outline=color, width=width)
        elif ntype == "text_symbol":
            color = TEXT_SYM_COLORS.get(fine, (180, 180, 180))
            x1, y1, x2, y2 = b; pad = 4
            drawer.rectangle([x1-pad, y1-pad, x2+pad, y2+pad], outline=color, width=2)
        else:  # dangling_text_symbol
            color = FE_COLORS.get(fe, FE_COLORS["OTHER"])
            x1, y1, x2, y2 = b; pad = 4
            drawer.rectangle([x1-pad, y1-pad, x2+pad, y2+pad], outline=color, width=1)
            drawer.rectangle([x1-pad+2, y1-pad+2, x2+pad-2, y2+pad-2], outline=color, width=1)

        # 라벨
        if ess or ntype in ("text_symbol", "dangling_text_symbol"):
            tag = n.get("tag")
            t = (tag[:14] + "..") if tag and len(tag) > 16 else (tag or "")
            f = (fine.replace("Normal_", "N").replace("_Valve", "V")
                     .replace("_", " ")[:18]) if fine else "?"
            label = f"{t} {f}".strip()
            try:
                tw = font.getlength(label) + 4
            except Exception:
                tw = len(label) * font_size * 0.7
            tx, ty = b[0], max(0, b[1] - font_size - 2)
            drawer.rectangle([tx, ty, tx + tw, ty + font_size + 2], fill=(255, 255, 255))
            drawer.text((tx + 2, ty), label, font=font, fill=color)

    img.save(out_path)


def _abstract_essentials(graph: dict) -> dict:
    """non-essential node 를 hide 하고 같은 pipe_group_id 의 edges 를 단일 logical edge
    로 stitch. PoC — chain 은 polyline_px 단순 concat. endpoint 정밀 매칭은 후속.

    원본 graph 는 안 건드림 (호출 측이 graph_raw.json 으로 따로 보존).
    """
    raw_nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []

    # essential 정의: exec_v3 graph 에는 explicit essential 필드가 없으므로
    #   - v3_is_valve == true  OR
    #   - fe_category ∈ {VALVE, INSTRUMENT, EQUIPMENT, PUMP, TANK, FITTING}
    # 텍스트라벨 / OTHER / dangling 등은 제외.
    _ESSENTIAL_CATEGORIES = {"VALVE", "INSTRUMENT", "EQUIPMENT", "PUMP", "TANK", "FITTING"}
    nodes_keep = [
        n for n in raw_nodes
        if n.get("v3_is_valve") is True
        or n.get("fe_category") in _ESSENTIAL_CATEGORIES
    ]

    def _node_key(n: dict) -> str | None:
        nid = n.get("node_id")
        if nid: return str(nid)
        bid = n.get("box_id")
        return f"sym_{bid}" if bid is not None else None

    essential_ids = {k for k in (_node_key(n) for n in nodes_keep) if k}

    groups: dict = {}
    loose: list = []
    for e in raw_edges:
        gid = e.get("pipe_group_id")
        if gid is None:
            loose.append(e)
        else:
            groups.setdefault(str(gid), []).append(e)

    new_edges: list = []
    for gid, group_edges in groups.items():
        chained: list = []
        for e in group_edges:
            for pt in (e.get("polyline_px") or []):
                chained.append(pt)
        if len(chained) < 2:
            continue
        from_node = next((e.get("from_node") for e in group_edges
                          if e.get("from_node") in essential_ids), None)
        to_node = next((e.get("to_node") for e in reversed(group_edges)
                        if e.get("to_node") in essential_ids), None)
        first = group_edges[0]
        new_edges.append({
            "edge_id": f"pipe_group_{gid}",
            "type": "pipe",
            "polyline_px": chained,
            "from_node": from_node,
            "to_node": to_node,
            "status": first.get("status"),
            "pipe_group_id": first.get("pipe_group_id"),
            "group_status": first.get("group_status"),
        })

    for e in loose:
        f = e.get("from_node") if e.get("from_node") in essential_ids else None
        t = e.get("to_node") if e.get("to_node") in essential_ids else None
        new_edges.append({**e, "from_node": f, "to_node": t})

    abstracted = dict(graph)
    abstracted["nodes"] = nodes_keep
    abstracted["edges"] = new_edges
    return abstracted


def run(render_out: dict, pipe_out: dict, classify_out: dict, out_dir: Path) -> dict:
    with StageTimer("G_export") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        graph_raw = _build_graph(pipe_out, classify_out)

        # 통계 (raw 기준)
        node_types = Counter(n["type"] for n in graph_raw["nodes"])
        sym_cat = Counter(n["category"] for n in graph_raw["nodes"] if n["type"] == "symbol")
        edge_status = Counter(e["group_status"] for e in graph_raw["edges"])
        print(f"  nodes (raw): {dict(node_types)}")
        print(f"  symbol FE category: {dict(sym_cat)}")
        print(f"  edge group_status: {dict(edge_status)}")

        # 추상화 — frontend/backend 가 받는 형태. 원본은 graph_raw.json 으로 보존.
        graph = _abstract_essentials(graph_raw)
        print(f"  nodes (abstracted): {len(graph['nodes'])} essential / {len(graph_raw['nodes'])} total")
        print(f"  edges (stitched): {len(graph['edges'])} / {len(graph_raw['edges'])} raw")

        stats = {
            "node_types": dict(node_types),
            "symbol_category": dict(sym_cat),
            "edge_status": dict(edge_status),
            "abstraction": {
                "nodes_total": len(graph_raw["nodes"]),
                "nodes_essential": len(graph["nodes"]),
                "edges_total": len(graph_raw["edges"]),
                "edges_stitched": len(graph["edges"]),
            },
        }

        out_json = out_dir / "graph.json"
        save_json(out_json, {
            # frontend 판별 (LooksLikeAiGraphResult) 에 필요 — 누락 시 legacy 경로로 빠짐
            "image_size_px": render_out["image_size_px"],
            **graph,
            "stats": stats,
        })
        # 디버깅용 원본 graph (full nodes + edges) 별도 보존.
        save_json(out_dir / "graph_raw.json", {
            "image_size_px": render_out["image_size_px"],
            **graph_raw,
            "stats": stats,
        })

        # overlay 는 raw 그대로 (시각상 모든 심볼 보임)
        out_overlay = out_dir / "overlay.png"
        _draw_overlay(graph_raw, out_overlay,
                      Path(render_out["full_classify_png"]))

    return {"graph_json": str(out_json), "overlay_png": str(out_overlay)}
