"""exec_v3 — DXF 단일 입력 → final graph.json 단일 출력.

흐름: A Render → B Detection → C Text 추출/분류 → D Text↔Symbol
      → E Pipe 연결관계 → F 심볼 분류 → G 최종 통합

CLI:
    python run.py --dxf /path/to/file.dxf --name dxf1
    python run.py --dxf ... --use-vlm           # P5 VLM hard-case (optional)
    python run.py --dxf ... --skip e_pipe       # 단계 skip (debugging)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent           # AI/pipeline/pid
sys.path.insert(0, str(HERE))                     # config.py 직접 import 가능
sys.path.insert(0, str(HERE.parent.parent))       # AI/ 를 sys.path 에 둬서 pipeline.pid 를 package 로 import

import config as C
from pipeline.pid.stages import a_render, b_detect, c_text_extract, d_text_match, e_pipe, f_classify, g_export


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dxf", required=True, help="입력 DXF 경로")
    ap.add_argument("--name", required=True, help="출력 디렉토리 prefix (예: dxf1)")
    ap.add_argument("--out-root", default=str(C.RUNS_DIR),
                    help=f"출력 루트 (default: {C.RUNS_DIR})")
    ap.add_argument("--use-vlm", action="store_true",
                    help="P5 VLM hard-case 보강 활성 (Qwen 27B 호출)")
    ap.add_argument("--skip", default="",
                    help="skip 할 단계 (콤마 구분, 예: 'e_pipe,f_classify')")
    args = ap.parse_args()

    dxf_path = Path(args.dxf).expanduser().resolve()
    if not dxf_path.exists():
        sys.exit(f"DXF 없음: {dxf_path}")

    out_root = Path(args.out_root) / args.name
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}

    print(f"\n=== exec_v3 ===")
    print(f"  dxf: {dxf_path}")
    print(f"  out: {out_root}")
    print(f"  use_vlm: {args.use_vlm}")
    print(f"  skip: {sorted(skip) if skip else '(none)'}")
    t0 = time.time()

    # A Render
    render_out = a_render.run(dxf_path, out_root / "01_render")

    # B Detection
    if "b_detect" in skip:
        from pipeline.pid.lib.common.io import load_json
        det_path = out_root / "02_detect" / "pred_clean.json"
        d = load_json(det_path)
        detect_out = {"pred_clean": str(det_path), "n_boxes": len(d["detections"]),
                      "detections": d["detections"]}
    else:
        detect_out = b_detect.run(render_out, out_root / "02_detect")

    # C Text 추출
    text_out = c_text_extract.run(render_out, out_root / "03_text")

    # D Text Match
    match_out = d_text_match.run(render_out, detect_out, text_out,
                                 out_root / "04_match", use_vlm=args.use_vlm)

    # E Pipe
    if "e_pipe" in skip:
        from pipeline.pid.lib.common.io import load_json
        cd = load_json(out_root / "05_pipe" / "chained.json")
        ad = load_json(out_root / "05_pipe" / "assoc.json")
        pt = load_json(out_root / "05_pipe" / "pipe_text.json")
        pg = load_json(out_root / "05_pipe" / "pipe_groups.json")
        pipe_out = {
            "polylines": cd["polylines"], "assoc_edges": ad["edges"],
            "pipe_text": pt, "polyline_status": pg["polyline_status"],
            "polyline_pipe_group": pg["polyline_pipe_group"],
            "group_symbols": {int(k): set(v) for k, v in pg["group_symbols"].items()},
        }
    else:
        pipe_out = e_pipe.run(render_out, detect_out, text_out, out_root / "05_pipe")

    # F Classify
    classify_out = f_classify.run(render_out, detect_out, text_out, match_out,
                                  out_root / "06_classify")

    # G Export — 최종 단일 graph
    final_out = g_export.run(render_out, pipe_out, classify_out, out_root / "07_final")

    elapsed = time.time() - t0
    print(f"\n✅ 완료 ({elapsed:.1f}s) → {final_out['graph_json']}")


if __name__ == "__main__":
    main()
