#!/usr/bin/env python
"""yh pipeline entry point — YH-Ai DXF hybrid (INSERT deterministic + AI fallback).

기반: `strict.services.hybrid_extract.build_hybrid_structure_from_dxf` (2026-05-17 평탄화).
    - INSERT block 직접 파싱 (deterministic, P/R/F1 = 1.0)
    - 옵션 AI fallback: 렌더 PNG 위 v2 YOLO

CLI:
    python run.py --dxf input.dxf --name run01 --out-root ./out
    python run.py --dxf input.dxf --name run01 --out-root ./out --enable-ai-fallback
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent  # AI/pipeline/strict/
AI_ROOT = HERE.parent.parent             # AI/
DEFAULT_MODELS_DIR = Path(os.environ.get("EXEC_V3_MODELS_DIR", str(AI_ROOT / "models")))
DEFAULT_AI_WEIGHTS = DEFAULT_MODELS_DIR / "v2_best.pt"

# sys.path 한 번 추가:
#   - HERE.parent  : 'strict' 를 top-level package 로 인식
#                    (from strict.m_X import ..., from strict.services.X import ...)
sys.path.insert(0, str(HERE.parent))


def main() -> int:
    ap = argparse.ArgumentParser(description="yh pipeline (DXF hybrid)")
    ap.add_argument("--dxf", type=Path, required=True, help="입력 DXF 파일")
    ap.add_argument("--name", default="run", help="출력 폴더 이름")
    ap.add_argument("--out-root", type=Path, required=True, help="출력 루트")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--enable-ai-fallback", action="store_true",
                    help="deterministic 으로 못 잡은 부분 v2 YOLO 로 보강 (default OFF)")
    ap.add_argument("--weights", type=Path, default=None,
                    help=f"AI fallback weights (default: {DEFAULT_AI_WEIGHTS})")
    ap.add_argument("--render-dpi", type=int, default=450)
    args = ap.parse_args()

    if not args.dxf.exists():
        print(f"[yh] DXF not found: {args.dxf}", file=sys.stderr)
        return 2

    out_dir = args.out_root / args.name
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"── [yh_extract] 시작 ──")
    print(f"[yh] dxf={args.dxf}")
    print(f"[yh] out={out_dir}")
    print(f"[yh] ai_fallback={args.enable_ai_fallback}")

    if args.enable_ai_fallback:
        weights = args.weights or DEFAULT_AI_WEIGHTS
        if not weights.exists():
            print(f"[yh] AI fallback weights not found: {weights} — disabling AI fallback", file=sys.stderr)
            args.enable_ai_fallback = False
        else:
            # image_analyze.DEFAULT_WEIGHTS 를 monkey-patch (또는 사용 시 weights 인자 전달)
            os.environ["YH_AI_WEIGHTS"] = str(weights)

    # hybrid_extract — 옛 web/services/ 가 AI/pipeline/strict/services/ 로 평탄화됨 (2026-05-17)
    try:
        from strict.services.hybrid_extract import build_hybrid_structure_from_dxf
    except ImportError as e:
        print(f"[yh] import failed: {e}", file=sys.stderr)
        print("[yh] strict/services/hybrid_extract.py + 의존(dxf_structure/image_analyze/structure) 확인 필요", file=sys.stderr)
        return 3

    # Build hybrid structure
    try:
        result = build_hybrid_structure_from_dxf(
            args.dxf,
            render_dpi=args.render_dpi,
            # 기타 인자는 default (iou_thr, dist_thr_px, yolo_conf, yolo_tile, yolo_overlap)
        )
    except Exception as e:
        print(f"[yh] extraction failed: {type(e).__name__}: {e}", file=sys.stderr)
        raise

    # native 포맷 보존 (디버깅용)
    ai_path = out_dir / "ai.json"
    ai_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[yh] wrote {ai_path}")

    # ai_graph_schema.md 준수 graph.json 변환
    graph_path = out_dir / "graph.json"
    graph_path.write_text(
        json.dumps(_to_graph_schema(result, args.dxf), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[yh] wrote {graph_path}")

    return 0


def _cls_to_category(model: str) -> str:
    c = (model or "").lower()
    if "valve" in c:                                              return "VALVE"
    if "pump" in c:                                               return "PUMP"
    if "tank" in c:                                               return "TANK"
    if any(k in c for k in ("sensor", "instrument", "gauge")):   return "INSTRUMENT"
    if any(k in c for k in ("filter", "heater", "equipment")):   return "EQUIPMENT"
    return "OTHER"


def _to_graph_schema(result: dict, dxf_path: Path) -> dict:
    """yh native result → ai_graph_schema.md 준수 dict."""
    img = result.get("image", {})
    W, H = img.get("width", 0), img.get("height", 0)

    # id → object 매핑 (edge에서 참조용)
    obj_by_id = {o["id"]: o for o in result.get("objects", [])}

    nodes = []
    for o in result.get("objects", []):
        bb = o.get("bounding_box", {})
        nodes.append({
            "node_id": f"sym_{o['id']}",
            "type": "symbol",
            "bbox_px": [bb.get("topX", 0), bb.get("topY", 0),
                        bb.get("bottomX", 0), bb.get("bottomY", 0)],
            "class_final": o.get("Model"),
            "category": _cls_to_category(o.get("Model", "")),
            "essential": o.get("confidence_grade") == "verified",
            "tag": o.get("text_associated") or None,
        })

    edges = []
    for i, e in enumerate(result.get("edges", [])):
        src, tgt = e.get("source"), e.get("target")
        edges.append({
            "edge_id": f"pipe_{i}",
            "type": "pipe",
            # yh는 polyline 없음 — FE가 from/to node 중심점 fallback으로 직선 처리
            "polyline_px": [],
            "from_node": f"sym_{src}" if src is not None else None,
            "to_node":   f"sym_{tgt}" if tgt is not None else None,
            "status": "connected" if (src is not None and tgt is not None) else "both_dangling",
            "group_status": "group_full" if (src is not None and tgt is not None) else "group_orphan",
            "pipe_group_id": None,
            "logical_group_id": None,
        })

    counts = result.get("counts", {})
    return {
        "image_size_px": [W, H],
        "image_path": f"{dxf_path.stem}.png",
        "scene": {"width": W, "height": H},
        "dxf_bbox": None,
        "nodes": nodes,
        "edges": edges,
        "groups": [],   # yh는 union-find 그룹 없음
        "n_nodes": len(nodes),
        "n_edges": len(edges),
        "n_groups": 0,
        "stats": counts,
    }


if __name__ == "__main__":
    sys.exit(main() or 0)
