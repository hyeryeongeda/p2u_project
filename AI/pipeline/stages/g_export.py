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


def run(render_out: dict, pipe_out: dict, classify_out: dict, out_dir: Path) -> dict:
    with StageTimer("G_export") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        graph = _build_graph(pipe_out, classify_out)

        # 통계
        node_types = Counter(n["type"] for n in graph["nodes"])
        sym_cat = Counter(n["category"] for n in graph["nodes"] if n["type"] == "symbol")
        edge_status = Counter(e["group_status"] for e in graph["edges"])
        print(f"  nodes: {dict(node_types)}")
        print(f"  symbol FE category: {dict(sym_cat)}")
        print(f"  edge group_status: {dict(edge_status)}")

        out_json = out_dir / "graph.json"
        save_json(out_json, {
            # frontend 판별 (LooksLikeAiGraphResult) 에 필요 — 누락 시 legacy 경로로 빠짐
            "image_size_px": render_out["image_size_px"],
            **graph,
            "stats": {
                "node_types": dict(node_types),
                "symbol_category": dict(sym_cat),
                "edge_status": dict(edge_status),
            },
        })

        out_overlay = out_dir / "overlay.png"
        _draw_overlay(graph, out_overlay,
                      Path(render_out["full_classify_png"]))

    return {"graph_json": str(out_json), "overlay_png": str(out_overlay)}
