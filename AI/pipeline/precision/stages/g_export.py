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
    pipe_text_groups = (pipe_out.get("pipe_text") or {}).get("polyline_group_id") or [None] * len(polylines)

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
        n["class_final"] = r.get("fine_class")  # FE alias mapper가 찾는 키 (Extra["class_final"])
        # FE AiGraphSceneMapper.cs 가 보는 필드 — ghost 렌더링 끄려면 명시.
        n["essential"] = _is_essential(r)
        nodes.append(n)

    # edges: pipes
    # self-loop 노이즈 drop — 큰 심볼(예: equipment) bbox 안에 양쪽 endpoint 가
    # 모두 떨어지는 polyline 은 심볼 내부 그림 디테일이지 실제 파이프가 아닌 경우 많음.
    # 두 단계 컷:
    #   1) 매우 짧은 (<=30px) self-loop  → 무조건 drop (명백한 노이즈)
    #   2) 단일 직선 + 중간 길이 (<=150px) → drop (심볼 body 가로지르는 내부 라인)
    # 다중 세그먼트(꺾인 폴리라인) 또는 150px 초과는 유지 — 실제 회수 라인 가능성.
    SELF_LOOP_DROP_HARD_PX = 30.0
    SELF_LOOP_DROP_STRAIGHT_PX = 150.0
    # closed-chain orphan loop drop — chain 후 endpoint_a == endpoint_b 인 폴리라인이
    # 어떤 심볼에도 안 닿으면 도면 frame/title block border 가 LINE 엔티티 여러 개로
    # split 되어 들어와 chain 단계에서 closed loop 로 묶인 케이스. DXF 의 closed 플래그는
    # entity 단위라 chain 결과는 잡지 못함.
    CLOSED_CHAIN_LOOP_TOL_PX = 1.0   # endpoint 동일 판정 허용 오차
    edges = []
    n_dropped_self_loop = 0
    n_dropped_orphan_loop = 0
    for i, p in enumerate(polylines):
        a = assoc_edges.get(i, {})
        from_sym = a.get("from_symbol")
        to_sym = a.get("to_symbol")
        pts = p.get("points_px") or []
        # chain 후 닫힌 loop 인지 (endpoint 좌표 동일) — orphan 일 때만 frame 후보로 drop.
        # 실제 recirculation line 은 양 endpoint 가 심볼에 닿으므로 from_sym/to_sym 채워짐.
        is_closed_chain = (
            len(pts) >= 2
            and abs(pts[0][0] - pts[-1][0]) <= CLOSED_CHAIN_LOOP_TOL_PX
            and abs(pts[0][1] - pts[-1][1]) <= CLOSED_CHAIN_LOOP_TOL_PX
        )
        if is_closed_chain and from_sym is None and to_sym is None:
            n_dropped_orphan_loop += 1
            continue
        if from_sym is not None and to_sym is not None:
            if from_sym == to_sym:
                length_px = p.get("length_px") or 0
                is_straight = len(pts) <= 2  # 직선 (꺾임 없음)
                if length_px <= SELF_LOOP_DROP_HARD_PX:
                    n_dropped_self_loop += 1
                    continue
                if is_straight and length_px <= SELF_LOOP_DROP_STRAIGHT_PX:
                    n_dropped_self_loop += 1
                    continue
                status = "self_loop"
            else:
                status = "connected"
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
            "logical_group_id": pipe_text_groups[i] if i < len(pipe_text_groups) else None,
        })
    if n_dropped_self_loop > 0:
        print(f"  dropped {n_dropped_self_loop} short/straight self-loop edges "
              f"(hard<={SELF_LOOP_DROP_HARD_PX}px, straight<={SELF_LOOP_DROP_STRAIGHT_PX}px)")
    if n_dropped_orphan_loop > 0:
        print(f"  dropped {n_dropped_orphan_loop} closed-chain orphan loops "
              f"(frame/title-block 추정)")

    # groups
    groups_export = []
    for g, syms in group_syms.items():
        ng = int(g) if isinstance(g, (int, str)) else g
        members = [i for i, pg in enumerate(poly_pipe_group) if pg == ng]
        ns = len(syms)
        gstat = "group_full" if ns >= 2 else ("group_partial" if ns == 1 else "group_orphan")
        groups_export.append({
            "group_id": ng,
            "status": gstat,
            "n_pipes": len(members),
            "n_symbols": ns,
            "pipe_ids": [f"pipe_{i}" for i in members],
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


# 도면 palette 10 종 (class_map.GOLD_TO_FINE 의 "palette 10" 주석 참조).
# essential 의 정의: 이 10 종에 해당하는 fine_class 만.
PALETTE10_FINE = {
    "Normal_Open_Air_Valve",
    "Normal_Close_Air_Valve",
    "3way_Valve",
    "4way_Valve",
    "Bellows_Pump",
    "Tank",
    "Heater",
    "Chemical_Filter",
    "Bubble_Cutter",
    "Concentrator",
}


def _is_essential(n: dict) -> bool:
    return n.get("fine_class") in PALETTE10_FINE


def _node_key(n: dict):
    nid = n.get("node_id")
    if nid: return str(nid)
    bid = n.get("box_id")
    return f"sym_{bid}" if bid is not None else None


def _node_center(n: dict):
    bbox = n.get("bbox_px")
    if not bbox or len(bbox) < 4: return None
    return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]


def _abstract_essentials(graph: dict) -> dict:
    """essential node 만 keep + non-essential node 를 통과하도록 edge stitch.

    토폴로지 기반:
      - non-essential 노드 N 에 붙은 edge degree==2 → 두 edge 를 하나로 머지
        (N 중심점을 거치는 단일 polyline). 반복 적용 (chain 형태도 처리).
      - degree>=3 → T-junction: 각 edge 의 N 쪽 endpoint 를 N 중심으로 당겨
        한 점에서 만나게. node 자체는 제거되고 edge 들은 공유 점에서 분기.

    원본 graph 는 안 건드림 (호출 측이 graph_raw.json 으로 보존).
    """
    from collections import defaultdict

    raw_nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []

    nodes_keep = [n for n in raw_nodes if _is_essential(n)]
    essential_keys = {k for k in (_node_key(n) for n in nodes_keep) if k}
    non_essential_by_key = {
        _node_key(n): n for n in raw_nodes
        if _node_key(n) and _node_key(n) not in essential_keys
    }

    # mutable copies — degree-2 머지 시 edges[i]=None 으로 marking
    edges: list = [dict(e) for e in raw_edges]

    def _touches() -> dict:
        out = defaultdict(list)  # ne_key → [(idx, "from_node"|"to_node")]
        for i, e in enumerate(edges):
            if e is None: continue
            for w in ("from_node", "to_node"):
                ep = e.get(w)
                if ep in non_essential_by_key:
                    out[ep].append((i, w))
        return out

    # 1) degree-2 반복 머지
    for _ in range(10000):  # paranoia bound
        touches = _touches()
        merged_any = False
        for ne_key, refs in list(touches.items()):
            if len(refs) != 2: continue
            center = _node_center(non_essential_by_key[ne_key])
            if center is None: continue
            i1, w1 = refs[0]
            i2, w2 = refs[1]
            e1, e2 = edges[i1], edges[i2]
            if e1 is None or e2 is None: continue
            poly1 = list(e1.get("polyline_px") or [])
            poly2 = list(e2.get("polyline_px") or [])
            if not poly1 or not poly2: continue

            # 방향 정렬: poly1 은 center 에서 끝나야, poly2 는 center 에서 시작해야
            if w1 == "from_node": poly1 = poly1[::-1]
            if w2 == "to_node":   poly2 = poly2[::-1]
            merged_poly = poly1 + [center] + poly2

            other1 = e1["to_node"] if w1 == "from_node" else e1["from_node"]
            other2 = e2["to_node"] if w2 == "from_node" else e2["from_node"]

            edges[i1] = {
                **e1,
                "edge_id": f"merge_{e1.get('edge_id', i1)}_{e2.get('edge_id', i2)}",
                "polyline_px": merged_poly,
                "from_node": other1,
                "to_node": other2,
            }
            edges[i2] = None
            merged_any = True
            break  # touches 재계산
        if not merged_any:
            break

    # 2) degree>=3: T-junction — N 쪽 endpoint 를 center 로 당기고 노드 참조 제거
    for ne_key, refs in _touches().items():
        if len(refs) < 3: continue
        center = _node_center(non_essential_by_key[ne_key])
        if center is None: continue
        for i, w in refs:
            e = edges[i]
            if e is None: continue
            poly = list(e.get("polyline_px") or [])
            if not poly: continue
            if w == "from_node":
                poly[0] = list(center)
                e["from_node"] = None
            else:
                poly[-1] = list(center)
                e["to_node"] = None
            e["polyline_px"] = poly

    # 3) 정리 — degree-1 (non-essential dangling) 도 endpoint 를 center 로
    for ne_key, refs in _touches().items():
        if len(refs) != 1: continue
        center = _node_center(non_essential_by_key[ne_key])
        if center is None: continue
        i, w = refs[0]
        e = edges[i]
        if e is None: continue
        poly = list(e.get("polyline_px") or [])
        if not poly: continue
        if w == "from_node":
            poly[0] = list(center)
            e["from_node"] = None
        else:
            poly[-1] = list(center)
            e["to_node"] = None
        e["polyline_px"] = poly

    final_edges = [e for e in edges if e is not None]
    abstracted = dict(graph)
    abstracted["nodes"] = nodes_keep
    abstracted["edges"] = final_edges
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
            "image_path": Path(render_out["full_classify_png"]).name,
            "scene": {
                "width": int(render_out["image_size_px"][0]),
                "height": int(render_out["image_size_px"][1]),
            },
            "dxf_bbox": render_out.get("dxf_bbox"),
            **graph,
            "stats": stats,
        })
        # 디버깅용 원본 graph (full nodes + edges) 별도 보존.
        save_json(out_dir / "graph_raw.json", {
            "image_size_px": render_out["image_size_px"],
            "image_path": Path(render_out["full_classify_png"]).name,
            "scene": {
                "width": int(render_out["image_size_px"][0]),
                "height": int(render_out["image_size_px"][1]),
            },
            "dxf_bbox": render_out.get("dxf_bbox"),
            **graph_raw,
            "stats": stats,
        })

        # overlay 는 raw 그대로 (시각상 모든 심볼 보임)
        out_overlay = out_dir / "overlay.png"
        _draw_overlay(graph_raw, out_overlay,
                      Path(render_out["full_classify_png"]))

    return {"graph_json": str(out_json), "overlay_png": str(out_overlay)}
