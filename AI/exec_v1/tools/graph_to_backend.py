"""graph.json (m07 산출) → backend.json 변환기.

backend 스키마 (schema_version 0.4):
    {
      "schema_version": "0.4",
      "scene": { "width": W, "height": H },
      "nodes": [{ id, type, x, y, width, height, rotation, label }],
      "edges": [{ id, from, to, pipe_segments: [{x1,y1,x2,y2}], direction }]
    }

매핑 요약:
    image_size_px [W,H]    → scene {width, height}
    sym_{i}                → S_{i:04d}
    bbox_px [x1,y1,x2,y2]  → x,y,width,height (rotation=0)
    category               → type (CATEGORY_MAP)
    tag (optional)         → label ("" 기본)
    pipe_{i}               → E_{j:04d}  (드롭한 edge 빼고 0부터 재번호)
    polyline_px [[x,y]...] → pipe_segments [{x1,y1,x2,y2}]
    from_node/to_node      → from/to ("S_{i:04d}")
    + direction = "undirected"

기본 정책:
    - from_node/to_node 둘 중 하나라도 null 이면 edge 드롭 (backend 예시들은 null 없음).
      --keep-dangling 으로 유지 가능 (그 경우 from/to 가 null 인 채로 출력).
    - self_loop (from==to) 는 유지.

사용:
    python graph_to_backend.py <input_graph.json> <output_backend.json>
    python graph_to_backend.py <input> <output> --keep-dangling
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


CATEGORY_MAP = {
    "VALVE":      "valve",
    "FITTING":    "fitting",
    "INSTRUMENT": "instrument",
    "ALARM":      "instrument",   # backend 에 alarm type 없음 → instrument 로 합침
    "EQUIPMENT":  "equipment",
    "TANK":       "equipment",    # backend 에 tank type 없음 → equipment 로 합침
    "OTHER":      "annotation",
}
DEFAULT_TYPE = "annotation"


def _node_id(sym_idx: int) -> str:
    return f"S_{sym_idx:04d}"


def _edge_id(idx: int) -> str:
    return f"E_{idx:04d}"


def _sym_idx_from_node_ref(node_ref: str | None) -> int | None:
    if node_ref is None:
        return None
    return int(node_ref.split("_", 1)[1])


def _polyline_to_segments(polyline: list) -> list[dict]:
    segs = []
    for (x1, y1), (x2, y2) in zip(polyline, polyline[1:]):
        segs.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2})
    return segs


def convert(graph: dict, *, keep_dangling: bool = False) -> dict:
    w, h = graph["image_size_px"]

    nodes_out = []
    for n in graph["nodes"]:
        sym_idx = _sym_idx_from_node_ref(n["node_id"])
        x1, y1, x2, y2 = n["bbox_px"]
        category = (n.get("category") or "").upper()
        nodes_out.append({
            "id": _node_id(sym_idx),
            "type": CATEGORY_MAP.get(category, DEFAULT_TYPE),
            "x": x1,
            "y": y1,
            "width": x2 - x1,
            "height": y2 - y1,
            "rotation": 0,
            "label": n.get("tag", "") or "",
        })

    edges_out = []
    next_idx = 0
    for e in graph["edges"]:
        from_idx = _sym_idx_from_node_ref(e.get("from_node"))
        to_idx = _sym_idx_from_node_ref(e.get("to_node"))
        if not keep_dangling and (from_idx is None or to_idx is None):
            continue

        edges_out.append({
            "id": _edge_id(next_idx),
            "from": _node_id(from_idx) if from_idx is not None else None,
            "to": _node_id(to_idx) if to_idx is not None else None,
            "pipe_segments": _polyline_to_segments(e["polyline_px"]),
            "direction": "undirected",
        })
        next_idx += 1

    return {
        "schema_version": "0.4",
        "scene": {"width": w, "height": h},
        "nodes": nodes_out,
        "edges": edges_out,
    }


def main():
    ap = argparse.ArgumentParser(description="ai graph.json → backend.json")
    ap.add_argument("input", type=Path, help="m07 graph.json 경로")
    ap.add_argument("output", type=Path, help="backend.json 출력 경로")
    ap.add_argument("--keep-dangling", action="store_true",
                    help="from/to 가 null 인 edge 도 유지 (기본은 드롭)")
    ap.add_argument("--indent", type=int, default=2)
    args = ap.parse_args()

    graph = json.loads(args.input.read_text(encoding="utf-8-sig"))
    backend = convert(graph, keep_dangling=args.keep_dangling)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(backend, ensure_ascii=False, indent=args.indent),
        encoding="utf-8",
    )

    print(f"[graph_to_backend] {args.input.name} -> {args.output}")
    print(f"  scene: {backend['scene']}")
    print(f"  nodes: {len(backend['nodes'])}  edges: {len(backend['edges'])}"
          f" (input edges: {len(graph['edges'])})")


if __name__ == "__main__":
    main()
