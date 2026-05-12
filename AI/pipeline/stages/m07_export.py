"""m07 — 모든 stage 산출물 통합 → 최종 graph.json (frontend 친화) + overlay.

## 동작 원리

이전 6단계의 JSON 들을 한 그래프 스키마로 합치는 단계. **신규 추론은 없음** (순수 통합).

### 입력
- m01: render meta (image_size_px, image_path)
- m02: pred_clean.json (symbol bbox)
- m03: classified.json + essential.json (선택, 있으면 노드 메타 부여)
- m04: match.json (per_symbol → tag 부여)
- m05: chained.json (polylines → edges)
- m06: assoc_nn.json + pipe_text.json + pipe_groups.json (status, group_status, line_numbers)

### 통합 스키마

**nodes** (= symbols) — 각 검출 박스가 한 노드:
- `node_id`: `sym_{i}` (0-based)
- `bbox_px`: [x1,y1,x2,y2]
- `category` + `category_conf`: cls_v1 결과 (보조용, 신뢰 ↓)
- `essential` + `essential_conf`: cls_v2 결과 (★ 신뢰)
- `tag`: M5 매칭 메인 텍스트 (예: 'MIXING TANK B')
- `pipe_groups`: 이 심볼이 닿은 pipe-group id 리스트 (hyperedge 식별)
- `reachable_symbols`: 같은 pipe-group 공유하는 다른 심볼 id 리스트 (graph reachability 결과)

**edges** (= pipes) — chain merge 후 polyline 단위:
- `edge_id`: `pipe_{i}`
- `polyline_px`: 좌표 시퀀스
- `from_node` / `to_node`: 직접 매칭 symbol id 또는 null
- `status`: connected / one_dangling / both_dangling / self_loop (직접 매칭 결과)
- `pipe_group_id`: union-find 동치 클래스
- `group_status`: ★ **권장 metric**. group_full / group_partial / group_orphan.
   `status` 보다 graph 진실에 가까움 (T-junction / open-end share 통해서라도 닿으면 full)
- `line_numbers` / `line_sizes` / `logical_group_id`: M5 텍스트 attribute

**groups** (= union-find 동치 클래스):
- 각 group 의 `status` (full/partial/orphan), `n_pipes`, `n_symbols`, 멤버 id
- group_full → 큰 순으로 정렬 (frontend 의 P&ID 흐름 추출용)

### 두 metric 비교 (`stats` 의)

- **direct_connected**: pipe 양 끝점이 각각 ≤50px 안에 symbol 닿는 경우. 단순. 평균 28~54%.
- **reach_pct (group_full + group_partial)**: ★ 진짜. T-junction / open-end share
  통해서라도 symbol 도달. 평균 78~88%. 사람이 도면을 "연결됐다" 고 판단하는 기준.

### Overlay (final viz)
- edges: group_status 색 (full=녹/partial=노랑/orphan=빨강)
- nodes: essential=true 진한 녹 (4px), false 연한 회색 (2px)
- nodes: tag 텍스트 박스 위에 (있으면)

### `_doc` 필드
graph.json 첫 번째 키. 스키마 자체에 사용법/필드 의미/frontend 권장사항 임베드 →
프론트엔드 개발자가 별도 문서 없이 바로 이해 가능.

### 산출
    {run_dir}/07_graph/
        graph.json          — ★ 최종 통합 그래프 (이게 진짜 deliverable)
        overlay.png         — group_status 색칠 + essential 강조 + tag
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SCHEMA_DOC = {
    "what_is_this": (
        "P&ID(Piping & Instrumentation Diagram) 도면을 자동 분석해 만든 graph JSON. "
        "DXF entity → YOLO 심볼 검출 → 분류 → 텍스트 매칭 → 배관 chain merge → "
        "심볼-배관 NN 매칭 → pipe-pipe union-find → 통합 graph."
    ),
    "pipeline_modules": {
        "m01_render": "DXF → 풀 PNG (color_swap_bw 검출용 + black 분류용) + meta",
        "m02_detect": "YOLO v7 검출 + tile NMS + size/contain postprocess",
        "m03_classify": "cls_v1 7-class + cls_v2 essential binary",
        "m04_text_match": "DXF text 추출 + 룰 분류 + NN 매칭",
        "m05_pipe_filter": "DXF entity → layer 필터 → 심볼/텍스트 마스킹 → endpoint chain",
        "m06_pipe_assoc": "endpoint-symbol NN + line text 부여 + pipe-pipe union-find",
        "m07_export": "최종 통합 graph (이 파일)",
    },
    "coordinate_system": "px (pixel) — image_size_px 의 좌상단 (0,0) 기준 (PIL 표준).",
    "node_fields": {
        "node_id": "sym_{int}",
        "type": "'symbol'",
        "bbox_px": "[x1, y1, x2, y2]",
        "category": "cls_v1 7-class (보조용, 정확도 ~0.61)",
        "category_conf": "<0.7 면 의심 권장",
        "essential": "cls_v2 binary — true 면 핵심 process 심볼 (정확도 ~0.99)",
        "essential_conf": "essential 의 confidence",
        "tag": "M5 매칭 결과 텍스트 (예: 'AV34'). 없으면 키 없음.",
        "pipe_groups": "이 symbol 이 닿은 pipe-group id 리스트",
        "reachable_symbols": "같은 pipe-group 공유하는 다른 symbol id 리스트",
    },
    "edge_fields": {
        "edge_id": "pipe_{int}",
        "type": "'pipe'",
        "polyline_px": "[[x,y], ...] — chain merge 후 corner 포함 가능",
        "from_node/to_node": "양 endpoint 매칭 symbol id (sym_{int}) 또는 null",
        "status": "직접 매칭 결과 — connected/one_dangling/both_dangling/self_loop",
        "pipe_group_id": "union-find 동치 클래스",
        "group_status": "★ 권장 metric — group_full(≥2sym)/group_partial(1sym)/group_orphan(0sym)",
        "line_numbers": "M5 매칭으로 부여된 line number text",
        "line_sizes": "line size text",
    },
    "two_metrics_explained": {
        "direct_connected": "양 endpoint 가 ≤tol_px 이내 symbol 닿는 경우. 단순 metric.",
        "graph_reach (group_full + group_partial)": "★ 진짜 metric. T-junction / open-end share 통해서라도 symbol 도달 가능.",
    },
    "frontend_recommendations": [
        "1. canvas 에 image_path 깔고 image_size_px 좌표계로 overlay",
        "2. node 그리기: bbox_px 사각형, essential=true 진하게",
        "3. edge 색은 group_status 우선 (full=녹/partial=노랑/orphan=빨강)",
        "4. node hover: tag + reachable_symbols 표시",
    ],
}


def _build_graph(prev: dict) -> dict:
    """모든 stage 결과를 통합한 graph dict 생성."""
    render = prev["render"]
    detect = json.loads(Path(prev["detect"]["pred_clean_path"]).read_text())
    # cls_v1 (classified) — 비활성 또는 누락 가능. None 으로 둬도 graph 동작.
    cls_path = (prev.get("classify") or {}).get("classified_path")
    classified = json.loads(Path(cls_path).read_text()) if cls_path else None
    ess_path = (prev.get("classify") or {}).get("essential_path")
    essential = json.loads(Path(ess_path).read_text()) if ess_path else None
    text_match = json.loads(Path(prev["text_match"]["match_path"]).read_text())
    chained = json.loads(Path(prev["pipe_filter"]["chained_path"]).read_text())
    assoc = json.loads(Path(prev["pipe_assoc"]["assoc_path"]).read_text())
    pipe_text = json.loads(Path(prev["pipe_assoc"]["pipe_text_path"]).read_text())
    pipe_groups = json.loads(Path(prev["pipe_assoc"]["pipe_groups_path"]).read_text())

    cls_records = {r["box_id"]: r for r in (classified.get("records", []) if classified else [])}
    ess_records = {r["box_id"]: r for r in (essential.get("records", []) if essential else [])}

    # symbol → main tag (가장 conf 높은 매칭 텍스트)
    sym_main_tag: dict = {}
    for ps in text_match.get("per_symbol", []):
        sid = ps.get("symbol_id")
        ts = ps.get("texts") or []
        if sid is not None and ts:
            t = ts[0]
            sym_main_tag[sid] = t.get("text") if isinstance(t, dict) else t

    # symbol → 닿은 pipe_group id
    sym_to_groups: dict = {}
    gs = pipe_groups.get("group_symbols", {})
    for gid_s, sym_ids in gs.items():
        for sid in sym_ids:
            sym_to_groups.setdefault(sid, set()).add(int(gid_s))

    # nodes
    symbols = detect["detections"]
    nodes = []
    _total_nodes = len(symbols)
    _step_nodes = max(1, _total_nodes // 10)
    for i, b in enumerate(symbols):
        if i % _step_nodes == 0 or i == _total_nodes - 1:
            print(f"[m07_export] node {i + 1}/{_total_nodes}")
        n = {"node_id": f"sym_{i}", "type": "symbol", "bbox_px": b}
        if i in cls_records:
            r = cls_records[i]
            n["category"] = r.get("class_name")
            n["category_conf"] = r.get("confidence")
        if i in ess_records:
            r = ess_records[i]
            n["essential"] = bool(r.get("essential"))
            n["essential_conf"] = r.get("confidence")
        if i in sym_main_tag:
            n["tag"] = sym_main_tag[i]
        n["pipe_groups"] = sorted(sym_to_groups.get(i, set()))
        peers = set()
        for gid in n["pipe_groups"]:
            for other in gs.get(str(gid), []):
                if other != i:
                    peers.add(other)
        n["reachable_symbols"] = sorted(peers)
        nodes.append(n)

    # edges
    polylines = chained["polylines"]
    assoc_edges = {e["pipe_id"]: e for e in assoc["edges"]}
    pipe_text_per = pipe_text.get("per_polyline") or [{} for _ in polylines]
    pipe_text_groups = pipe_text.get("polyline_group_id") or [None] * len(polylines)
    poly_pipe_group = pipe_groups.get("polyline_pipe_group")
    poly_status = pipe_groups.get("polyline_status")

    edges = []
    n_connected = 0
    _total_edges = len(polylines)
    _step_edges = max(1, _total_edges // 10)
    for i, p in enumerate(polylines):
        if i % _step_edges == 0 or i == _total_edges - 1:
            print(f"[m07_export] edge {i + 1}/{_total_edges}")
        a = assoc_edges.get(i, {})
        from_sym = a.get("from_symbol")
        to_sym = a.get("to_symbol")
        if from_sym is not None and to_sym is not None:
            status = "self_loop" if from_sym == to_sym else "connected"
            if status == "connected":
                n_connected += 1
        elif from_sym is None and to_sym is None:
            status = "both_dangling"
        else:
            status = "one_dangling"

        meta = pipe_text_per[i] if i < len(pipe_text_per) else {}
        gid = poly_pipe_group[i] if poly_pipe_group and i < len(poly_pipe_group) else None
        gstat = poly_status[i] if poly_status and i < len(poly_status) else None

        edges.append({
            "edge_id": f"pipe_{i}", "type": "pipe",
            "polyline_px": p["points_px"],
            "length_px": p.get("length_px"),
            "from_node": f"sym_{from_sym}" if from_sym is not None else None,
            "to_node": f"sym_{to_sym}" if to_sym is not None else None,
            "status": status,
            "pipe_group_id": gid,
            "group_status": gstat,
            "layers": p.get("layers", []),
            "line_numbers": [t["text"] for t in meta.get("line_numbers", [])],
            "line_sizes": [t["text"] for t in meta.get("line_sizes", [])],
            "logical_group_id": pipe_text_groups[i] if i < len(pipe_text_groups) else None,
        })

    # groups
    groups_export = []
    for gid_s, sym_ids in gs.items():
        gid = int(gid_s)
        members = [i for i, g in enumerate(poly_pipe_group) if g == gid]
        ns = len(sym_ids)
        gstat = "group_full" if ns >= 2 else ("group_partial" if ns == 1 else "group_orphan")
        groups_export.append({
            "group_id": gid, "status": gstat,
            "n_pipes": len(members), "n_symbols": ns,
            "pipe_ids": [f"pipe_{i}" for i in members],
            "symbol_ids": [f"sym_{s}" for s in sym_ids],
        })
    order = {"group_full": 0, "group_partial": 1, "group_orphan": 2}
    groups_export.sort(key=lambda g: (order[g["status"]], -g["n_symbols"], -g["n_pipes"]))

    n_full = sum(1 for e in edges if e.get("group_status") == "group_full")
    n_partial = sum(1 for e in edges if e.get("group_status") == "group_partial")
    n_orphan = sum(1 for e in edges if e.get("group_status") == "group_orphan")

    return {
        "_doc": SCHEMA_DOC,
        "image_size_px": render["image_size_px"],
        "dxf_bbox": render.get("dxf_bbox"),  # [xmin,ymin,xmax,ymax] — overlay 좌표 정합용
        "image_path": str(Path(render["full_png"]).name),  # relative — 같은 폴더 추정
        "n_nodes": len(nodes),
        "n_edges": len(edges),
        "n_groups": len(groups_export),
        "stats": {
            "direct_connected": n_connected,
            "self_loop": sum(1 for e in edges if e["status"] == "self_loop"),
            "one_dangling": sum(1 for e in edges if e["status"] == "one_dangling"),
            "both_dangling": sum(1 for e in edges if e["status"] == "both_dangling"),
            "group_full": n_full, "group_partial": n_partial, "group_orphan": n_orphan,
            "reach_pct": round(100 * (n_full + n_partial) / max(1, len(edges)), 1),
            "essential_nodes": sum(1 for n in nodes if n.get("essential")),
            "with_line_number": sum(1 for e in edges if e["line_numbers"]),
            "with_line_size": sum(1 for e in edges if e["line_sizes"]),
            "with_tag": sum(1 for n in nodes if n.get("tag")),
        },
        "nodes": nodes, "edges": edges, "groups": groups_export,
    }


GROUP_COLOR = {
    "group_full":    (40, 170, 60),
    "group_partial": (255, 200, 0),
    "group_orphan":  (220, 30, 30),
}


def _final_overlay(graph: dict, full_png: Path, out_path: Path) -> None:
    Image.MAX_IMAGE_PIXELS = None
    img = Image.open(full_png).convert("RGB")
    draw = ImageDraw.Draw(img)

    # font
    font = None
    for fp in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(fp).exists():
            font = ImageFont.truetype(fp, 16)
            break

    # edges (group_status 색)
    for e in graph["edges"]:
        st = e.get("group_status") or "group_orphan"
        color = GROUP_COLOR.get(st, (180, 180, 180))
        pts = [(int(x), int(y)) for x, y in e["polyline_px"]]
        if len(pts) >= 2:
            draw.line(pts, fill=color, width=3)

    # nodes (essential 강조 + tag)
    for n in graph["nodes"]:
        b = n["bbox_px"]
        ess = n.get("essential", False)
        color = (40, 170, 60) if ess else (160, 160, 160)
        width = 4 if ess else 2
        draw.rectangle(b, outline=color, width=width)
        tag = n.get("tag")
        if tag and font:
            draw.text((b[0], max(0, b[1] - 18)), tag, fill=(20, 20, 20), font=font)

    img.thumbnail((3000, 3000))
    img.save(out_path)


def run(prev: dict, out_dir: Path) -> dict:
    """prev = {render, detect, classify?, text_match, pipe_filter, pipe_assoc} dicts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    graph = _build_graph(prev)

    out_json = out_dir / "graph.json"
    out_json.write_text(json.dumps(graph, ensure_ascii=False, indent=2))
    print(f"[m07] graph: nodes={graph['n_nodes']}  edges={graph['n_edges']}  "
          f"groups={graph['n_groups']}  reach={graph['stats']['reach_pct']}%")
    print(f"[m07] essential={graph['stats']['essential_nodes']}  "
          f"with_tag={graph['stats']['with_tag']}  "
          f"with_line_number={graph['stats']['with_line_number']}")

    full_png = Path(prev["render"]["full_png"])
    _final_overlay(graph, full_png, out_dir / "overlay.png")

    print(f"[m07] saved -> {out_dir}")
    return {"graph_path": str(out_json), "stats": graph["stats"]}
