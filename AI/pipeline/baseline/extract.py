"""v22 extract — DXF-native pipe/connection extraction.

⚠ DEPRECATED — 본 단일 스크립트는 참고용/legacy 로 보존. 운영은 m1_render~m12_orchestrator
   패키지로 분리됨. run.py 가 m12_orchestrator.run_pipeline() 호출.

원본: ~/MJ-AI/extract_v22_dxf.py (GS-AI/semes/* 의존)
이식: backend AI/lib/{sd,pc} 의 평탄 모듈 import 로 전환 (legacy stages 와 동일 패턴)

Pipeline:
  1. Render DXF via dxf_render -> PNG_dxf + FullRenderInfo.
  2. v22 YOLO inference on PNG_dxf -> symbol bboxes (in dxf-render-px).
  3. DXF entity collection -> LineRecord (px coords share v22's space).
  4. Filter (layer / in_block / closed / min_len)
     -> Mask with v22 sym bboxes (Liang-Barsky clip + extension recovery)
     -> Cross-intersection split (T-junctions)
     -> Snap endpoints onto sym bbox edges
     -> Endpoint chaining -> polylines + node graph
     -> Pipe-pipe union-find (endpoint share / T / open-end natural continuation)
     -> Symbol association (NN with class-aware ports).
  5. Output ai.json (v22-extract schema, with edges + connections + pipes)
     + backend.json (frontend-friendly nodes/edges/groups).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import ezdxf
import yaml
from ultralytics import YOLO

# AI/lib/{sd,pc} 를 sys.path 에 추가 (backend pid 의 config.py 와 동일 패턴).
# extract.py 가 직접 실행되든 v22/run.py 가 호출하든 동작.
_HERE = Path(__file__).resolve().parent           # AI/pipeline/v22/
_AI_ROOT = _HERE.parent.parent                     # AI/
for _sub in ("sd", "pc"):
    _p = _AI_ROOT / "lib" / _sub
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from dxf_render import render_full_to_png, FullRenderInfo  # noqa: E402
from dxf_lines import collect_lines  # noqa: E402
from line_filter import filter_records  # noqa: E402
from symbol_mask import mask_record  # noqa: E402
from cross_intersect import split_segments_at_intersections  # noqa: E402
from snap import snap_segments  # noqa: E402
from endpoint_graph import chain_segments  # noqa: E402
from pipe_union import union_polylines  # noqa: E402
from symbol_assoc import associate  # noqa: E402


def coarse_port_class(fine: str) -> str:
    """v22 fine class -> coarse category recognized by class_aware_ports."""
    s = fine.lower()
    if "valve" in s or s.endswith("_value"):
        return "VALVE"
    if ("pump" in s or "heater" in s or "concentrator" in s or "filter" in s
            or "exchanger" in s or "compressor" in s):
        return "EQUIPMENT"
    if "tank" in s or "vessel" in s or "drum" in s:
        return "TANK"
    if ("sensor" in s or "instrument" in s or "transmitter" in s
            or "indicator" in s or "gauge" in s or "detector" in s
            or "circle" in s):
        return "INSTRUMENT"
    if ("flange" in s or "fitting" in s or "tee" in s or "elbow" in s
            or "reducer" in s):
        return "FITTING"
    return "OTHER"


def run_yolo(weights, data_yaml, png_path, imgsz, conf, device):
    with open(data_yaml) as f:
        data = yaml.safe_load(f)
    names_raw = data["names"]
    if isinstance(names_raw, list):
        names = names_raw
    else:
        names = [names_raw[i] for i in sorted(names_raw.keys())]
    model = YOLO(str(weights))
    res = model.predict(str(png_path), imgsz=imgsz, conf=conf,
                        device=device, verbose=False)[0]
    boxes = res.boxes
    syms = []
    for i, (xyxy, c, cls) in enumerate(zip(
            boxes.xyxy.cpu().numpy(),
            boxes.conf.cpu().numpy(),
            boxes.cls.cpu().numpy())):
        x1, y1, x2, y2 = [float(v) for v in xyxy]
        cid = int(cls)
        cname = names[cid] if cid < len(names) else f"class_{cid}"
        cname = cname.replace(" ", "_").lower()
        syms.append({
            "idx": i, "id": f"S_{i:04d}",
            "bbox": (x1, y1, x2, y2), "class": cname, "conf": float(c),
        })
    return syms, names


def build_symbol_dicts(syms):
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dxf", required=True, type=Path)
    ap.add_argument("--weights", required=True, type=Path)
    ap.add_argument("--data-yaml", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--conf", type=float, default=0.30)
    ap.add_argument("--device", default="cuda:1")
    ap.add_argument("--render-height-in", type=float, default=40.0)
    ap.add_argument("--render-dpi", type=int, default=200)
    ap.add_argument("--mask-extend-px", type=float, default=50.0)
    ap.add_argument("--snap-range-px", type=float, default=25.0)
    ap.add_argument("--chain-eps-px", type=float, default=10.0)
    ap.add_argument("--union-eps-endpoint", type=float, default=10.0)
    ap.add_argument("--union-t-thr-px", type=float, default=2.5)
    ap.add_argument("--union-open-end-eps", type=float, default=25.0)
    ap.add_argument("--assoc-tolerance-px", type=float, default=20.0)
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    log = {"input_dxf": str(args.dxf), "weights": str(args.weights),
           "started": datetime.now().isoformat()}

    print(f"[render] {args.dxf.name} -> PNG (height_in={args.render_height_in}, dpi={args.render_dpi})")
    doc = ezdxf.readfile(str(args.dxf))
    png_path = args.out / "_page.png"
    info: FullRenderInfo = render_full_to_png(
        doc, png_path,
        target_height_in=args.render_height_in,
        dpi=args.render_dpi,
        include_huge=False,
        color_policy="color_swap_bw",
    )
    W, H = info.image_size_px
    log["render"] = {"png": str(png_path), "image_size_px": [W, H],
                     "dxf_bbox": list(info.bbox_dxf)}

    print(f"[yolo] inference on {png_path.name} (imgsz={args.imgsz}, device={args.device})")
    syms, _ = run_yolo(args.weights, args.data_yaml, png_path,
                       args.imgsz, args.conf, args.device)
    sym_bboxes = [s["bbox"] for s in syms]
    sym_classes = [coarse_port_class(s["class"]) for s in syms]
    sym_class_conf = [s["conf"] for s in syms]
    log["yolo"] = {"n_symbols": len(syms),
                   "class_dist": {c: sym_classes.count(c) for c in set(sym_classes)}}
    print(f"  detected {len(syms)} symbols; class_dist={log['yolo']['class_dist']}")

    raw_records = [r.to_dict() for r in collect_lines(args.dxf, info, arc_mode="jump")]
    log["lines_raw"] = len(raw_records)
    print(f"[lines] raw entities: {len(raw_records)}")

    kept, fstat = filter_records(raw_records, drop_in_block=True,
                                 drop_closed=True, min_length_px=3.0)
    log["lines_filtered"] = fstat
    print(f"[lines] filter: {fstat['n_in']} -> {fstat['n_out']}  drops={fstat['drops']}")

    segments = []
    for r in kept:
        subs = mask_record(r, sym_bboxes, sym_boxes=sym_bboxes,
                           extend_max_px=args.mask_extend_px, inner_margin=5.0)
        segments.extend(subs)
    log["after_mask"] = len(segments)
    print(f"[mask] {fstat['n_out']} entities -> {len(segments)} sub-segments")

    segments, ci_stats = split_segments_at_intersections(segments)
    log["after_cross_split"] = {"n": len(segments), "stats": ci_stats}
    print(f"[cross] split -> {len(segments)}  stats={ci_stats}")

    segments, snap_stats = snap_segments(segments, sym_bboxes,
                                         snap_range=args.snap_range_px)
    log["snap"] = snap_stats
    print(f"[snap] snap_a={snap_stats['n_snapped_a']} snap_b={snap_stats['n_snapped_b']}")

    chain_out = chain_segments(segments, eps_px=args.chain_eps_px)
    polylines = chain_out["polylines"]
    log["chain"] = chain_out["stats"]
    print(f"[chain] polylines={len(polylines)}  junctions={chain_out['stats']['n_junction']}  "
          f"open_ends={chain_out['stats']['n_endpoint']}")

    pu = union_polylines(polylines,
                         eps_endpoint=args.union_eps_endpoint,
                         t_thr_px=args.union_t_thr_px,
                         open_end_eps=args.union_open_end_eps)
    poly_group = pu["polyline_pipe_group"]
    log["pipe_union"] = pu["stats"]
    print(f"[union] groups={pu['n_groups']}  endpoint_unions={pu['stats']['n_endpoint_unions']}  "
          f"t_unions={pu['stats']['n_t_unions']}  open_end_unions={pu['stats']['n_open_end_unions']}")

    assoc = associate(polylines, sym_bboxes,
                      tolerance_px=args.assoc_tolerance_px,
                      symbol_classes=sym_classes,
                      symbol_class_conf=sym_class_conf,
                      class_conf_threshold=0.5,
                      image_size=(W, H), boundary_margin_px=80.0)
    raw_edges = assoc["edges"]
    log["assoc"] = assoc["stats"]
    print(f"[assoc] both_connected={assoc['stats']['n_both_connected']}  "
          f"one_dangling={assoc['stats']['n_one_dangling']}  "
          f"both_dangling={assoc['stats']['n_both_dangling']}")

    group_to_polys = defaultdict(list)
    for i, g in enumerate(poly_group):
        group_to_polys[g].append(i)
    poly_to_endpoint_syms = {}
    for e in raw_edges:
        ss = set()
        if e["from_symbol"] is not None:
            ss.add(e["from_symbol"])
        if e["to_symbol"] is not None:
            ss.add(e["to_symbol"])
        poly_to_endpoint_syms[e["pipe_id"]] = ss
    group_syms = {}
    for g, polys in group_to_polys.items():
        ss = set()
        for pi in polys:
            ss |= poly_to_endpoint_syms.get(pi, set())
        group_syms[g] = ss

    sym_records = build_symbol_dicts(syms)

    pipes_out = []
    for i, p in enumerate(polylines):
        pts = [[round(float(x), 1), round(float(y), 1)] for x, y in p["points_px"]]
        pipes_out.append({
            "id": f"P_{i:04d}",
            "polyline": pts,
            "length_px": p.get("length_px"),
            "group_id": int(poly_group[i]),
        })

    edges_out = []
    connections_out = []
    edge_idx = 0
    conn_idx = 0
    for e in raw_edges:
        pi = e["pipe_id"]
        from_sym = e["from_symbol"]
        to_sym = e["to_symbol"]
        from_id = f"S_{from_sym:04d}" if from_sym is not None else None
        to_id = f"S_{to_sym:04d}" if to_sym is not None else None
        polyline = pipes_out[pi]["polyline"]
        eid = f"E_{edge_idx:04d}"; edge_idx += 1
        g = poly_group[pi]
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

    # graph-reach connections — symbol pairs sharing a pipe-group (covers indirect
    # connections via T-junction / open-end natural continuation). These are the
    # *primary* connection edges reported to downstream consumers.
    direct_pairs = {tuple(sorted([c["a"], c["b"]])) for c in connections_out
                    if c["a"] and c["b"]}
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

    n_open_ends = chain_out["stats"]["n_endpoint"]
    n_junctions = chain_out["stats"]["n_junction"]
    n_orphan_pipes = sum(1 for g, syms_g in group_syms.items() if len(syms_g) == 0
                         for _ in group_to_polys[g])

    metadata = {
        "sourceFile": str(args.dxf),
        "parseDate": datetime.now().isoformat(),
        "drawingExtents": {"x": 0, "y": 0, "width": W, "height": H},
        "drawingROI": {"x0": 0, "y0": 0, "x1": W, "y1": H},
        "totals": {
            "symbols": len(syms),
            "pipes": len(pipes_out),
            "texts": 0,
            "edges": len(edges_out),
            "connections": len(reach_connections),
            "direct_connections": len(connections_out),
            "junctions": n_junctions,
            "open_ends": n_open_ends,
            "orphanPipes": n_orphan_pipes,
            "pipe_groups": pu["n_groups"],
            "graph_reach_pairs": len(reach_pairs),
            "graph_reach_full": sum(1 for e in edges_out if e["graph_reach"] == "group_full"),
            "graph_reach_partial": sum(1 for e in edges_out if e["graph_reach"] == "group_partial"),
            "graph_reach_orphan": sum(1 for e in edges_out if e["graph_reach"] == "group_orphan"),
        },
        "model": str(args.weights),
        "render": {"target_height_in": args.render_height_in, "dpi": args.render_dpi,
                   "image_size_px": [W, H], "dxf_bbox": list(info.bbox_dxf)},
    }

    ai = {
        "schemaVersion": "v22-dxf-extract-1.1",
        "metadata": metadata,
        "symbols": sym_records,
        "edges": edges_out,
        "connections": reach_connections,
        "direct_connections": connections_out,
        "pipes": pipes_out,
        "texts": [],
        "warnings": [],
    }
    (args.out / "ai.json").write_text(json.dumps(ai, ensure_ascii=False, indent=2))
    print(f"[done] ai.json -> {args.out / 'ai.json'}")
    print(f"[totals] symbols={len(syms)}  pipes={len(pipes_out)}  "
          f"edges={len(edges_out)}  connections={len(reach_connections)} "
          f"(direct={len(connections_out)}, reach_pairs={len(reach_pairs)})  "
          f"junctions={n_junctions}  open_ends={n_open_ends}  "
          f"groups={pu['n_groups']}  orphans={n_orphan_pipes}")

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
        "image_size_px": [W, H],
        "image_path": png_path.name,
        "scene": {"width": W, "height": H},
        "dxf_bbox": list(info.bbox_dxf),
        "n_nodes": len(nodes_be), "n_edges": len(edges_be), "n_groups": len(groups_be),
        "nodes": nodes_be, "edges": edges_be, "groups": groups_be,
        "stats": metadata["totals"],
    }
    (args.out / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=2))

    log["finished"] = datetime.now().isoformat()
    (args.out / "extract.log").write_text(json.dumps(log, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
