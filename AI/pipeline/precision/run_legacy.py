"""legacy v7 — DXF 입력을 m01~m07 파이프라인으로 처리.

새 exec_v3(run.py)는 symbol_detect_v9 + cls_v3/v5 계열을 담당하고,
이 파일은 symbol_detect_v7 계열을 계속 실행할 수 있게 남겨둔 호환 entry point.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from config import CFG, print_env  # noqa: E402

CFG.apply_gpu_to_current_process()

from stages import m01_render, m02_detect, m03_classify  # noqa: E402
from stages import m04_text_match, m05_pipe_filter  # noqa: E402
from stages import m06_pipe_assoc, m07_export  # noqa: E402


def _tick(stage: str, timings: dict[str, float], fn):
    t0 = time.time()
    print(f"\n--- {stage} ---")
    result = fn()
    dt = time.time() - t0
    timings[stage] = round(dt, 2)
    print(f"--- {stage} done ({dt:.1f}s) ---")
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="legacy v7 AI pipeline — DXF → graph")
    ap.add_argument("--dxf", type=Path, required=True, help="입력 DXF 경로")
    ap.add_argument("--name", required=True, help="출력 디렉터리 이름")
    ap.add_argument("--out-root", default=str(CFG.output_dir), help="출력 루트")
    ap.add_argument("--render-height-in", type=float, default=40.0)
    ap.add_argument("--render-dpi", type=int, default=200)
    ap.add_argument("--detect-conf", type=float, default=0.25)
    ap.add_argument("--detect-iou", type=float, default=0.45)
    ap.add_argument("--detect-tile", type=int, default=1024)
    ap.add_argument("--detect-overlap", type=int, default=256)
    ap.add_argument("--text-max-dist", type=float, default=200.0)
    ap.add_argument("--pipe-eps-px", type=float, default=10.0)
    ap.add_argument("--pipe-snap-range", type=float, default=40.0)
    ap.add_argument("--pipe-min-length", type=float, default=3.0)
    ap.add_argument("--assoc-tol-px", type=float, default=50.0)
    ap.add_argument("--assoc-pipe-text-dist", type=float, default=30.0)
    ap.add_argument("--union-eps-endpoint", type=float, default=10.0)
    ap.add_argument("--union-open-end-eps", type=float, default=25.0)
    args = ap.parse_args()

    if not args.dxf.exists():
        raise SystemExit(f"DXF 없음: {args.dxf}")

    print_env()
    run_dir = Path(args.out_root) / args.name
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n=== legacy v7 run_dir: {run_dir} ===\n")

    prev: dict = {}
    timings: dict[str, float] = {}

    prev["render"] = _tick("m01_render", timings, lambda: m01_render.run(
        args.dxf, run_dir / "01_render",
        target_height_in=args.render_height_in, dpi=args.render_dpi))

    prev["detect"] = _tick("m02_detect", timings, lambda: m02_detect.run(
        prev["render"], CFG.detect_weights, run_dir / "02_detect",
        conf=args.detect_conf, iou=args.detect_iou,
        tile=args.detect_tile, overlap=args.detect_overlap))

    if CFG.ess_weights.exists():
        prev["classify"] = _tick("m03_classify", timings, lambda: m03_classify.run(
            prev["render"], prev["detect"],
            CFG.cls_weights, CFG.ess_weights, run_dir / "03_classify"))
    else:
        print(f"\n--- m03_classify ---")
        print(f"[m03] SKIPPED — ess_weights not found: {CFG.ess_weights}")
        print(f"--- m03_classify done (0.0s) ---")

    prev["text_match"] = _tick("m04_text_match", timings, lambda: m04_text_match.run(
        prev["render"], prev["detect"], run_dir / "04_text_match",
        max_dist=args.text_max_dist))

    prev["pipe_filter"] = _tick("m05_pipe_filter", timings, lambda: m05_pipe_filter.run(
        prev["render"], prev["detect"], prev["text_match"],
        run_dir / "05_pipe",
        min_length_px=args.pipe_min_length,
        snap_range=args.pipe_snap_range, eps_px=args.pipe_eps_px))

    prev["pipe_assoc"] = _tick("m06_pipe_assoc", timings, lambda: m06_pipe_assoc.run(
        prev["render"], prev["detect"], prev.get("classify"),
        prev["text_match"], prev["pipe_filter"], run_dir / "06_assoc",
        tol_px=args.assoc_tol_px,
        text_max_dist=args.assoc_pipe_text_dist,
        union_eps_endpoint=args.union_eps_endpoint,
        union_open_end_eps=args.union_open_end_eps))

    prev["export"] = _tick("m07_export", timings, lambda: m07_export.run(
        prev, run_dir / "07_graph"))

    (run_dir / "run_meta.json").write_text(json.dumps({
        "dxf_path": str(args.dxf.resolve()),
        "args": {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
        "timings_sec": timings,
        "config": {
            "gpu_device": CFG.gpu_device,
            "detect_weights": str(CFG.detect_weights),
            "cls_weights": str(CFG.cls_weights),
            "ess_weights": str(CFG.ess_weights),
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== legacy v7 done ({sum(timings.values()):.1f}s total) ===")
    print(f"output: {run_dir}")


if __name__ == "__main__":
    main()
