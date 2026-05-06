"""exec_v1 — DXF → graph 단일 entry point.

사용:
    python run.py --dxf path/to/foo.dxf
    python run.py --dxf path/to/foo.dxf --name myrun --enable-vlm
    python run.py --dxf path/to/foo.dxf --from m05      # m01-m04 캐시된 거 있으면 skip 후 m05 부터
    python run.py --dxf path/to/foo.dxf --only m07      # m07 만 (이전 stage 산출물 필요)

환경 설정:
    .env 파일 또는 환경변수. 자세히는 .env.example, INSTALL.md 참조.
    핵심: SEMES_GPU_DEVICE (=0/1/...).

산출:
    {SEMES_OUTPUT_DIR}/{name}/
        01_render/  02_detect/  03_classify/  04_text_match/
        05_pipe/    06_assoc/   07_graph/
        run_meta.json   ← 모든 stage 상태/timing
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

# config 가 sys.path 부트스트랩 + .env 로드
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import CFG, EXEC_ROOT, print_env  # noqa: E402

# CUDA 가시성 적용 (ultralytics import 전)
CFG.apply_gpu_to_current_process()

# stages
from stages import m01_render, m02_detect, m03_classify  # noqa: E402
from stages import m04_text_match, m05_pipe_filter  # noqa: E402
from stages import m06_pipe_assoc, m07_export  # noqa: E402


STAGE_ORDER = ["m01", "m02", "m03", "m04", "m05", "m06", "m07"]


def _make_run_dir(dxf_path: Path, name: str | None) -> Path:
    if name:
        run_name = name
    else:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_name = f"{dxf_path.stem}_{ts}"
    out = CFG.output_dir / run_name
    out.mkdir(parents=True, exist_ok=True)
    return out


def _need(stage: str, args) -> bool:
    if args.only:
        return stage == args.only
    if args.from_stage:
        idx_from = STAGE_ORDER.index(args.from_stage)
        idx_this = STAGE_ORDER.index(stage)
        return idx_this >= idx_from
    return True


def _load_existing_meta(run_dir: Path) -> dict:
    """이전 run 의 stage 산출물을 dict 형태로 복원 (--from / --only 시 prev_meta 채우기 위해)."""
    out = {}
    if (run_dir / "01_render" / "meta.json").exists():
        out["render"] = json.loads((run_dir / "01_render" / "meta.json").read_text())
    if (run_dir / "02_detect" / "pred_clean.json").exists():
        src = json.loads((run_dir / "02_detect" / "pred_clean.json").read_text())
        out["detect"] = {
            "pred_clean_path": str(run_dir / "02_detect" / "pred_clean.json"),
            "n_detections": len(src.get("detections", [])),
        }
    if (run_dir / "03_classify" / "classified.json").exists():
        out["classify"] = {
            "classified_path": str(run_dir / "03_classify" / "classified.json"),
            "essential_path": str(run_dir / "03_classify" / "essential.json"),
        }
    if (run_dir / "04_text_match" / "match_nn.json").exists():
        match_path = run_dir / "04_text_match" / "match_vlm.json"
        if not match_path.exists():
            match_path = run_dir / "04_text_match" / "match_nn.json"
        out["text_match"] = {
            "texts_path": str(run_dir / "04_text_match" / "texts.json"),
            "match_path": str(match_path),
        }
    if (run_dir / "05_pipe" / "chained.json").exists():
        out["pipe_filter"] = {
            "raw_path": str(run_dir / "05_pipe" / "raw.json"),
            "filtered_path": str(run_dir / "05_pipe" / "filtered.json"),
            "chained_path": str(run_dir / "05_pipe" / "chained.json"),
        }
    if (run_dir / "06_assoc" / "assoc_nn.json").exists():
        out["pipe_assoc"] = {
            "assoc_path": str(run_dir / "06_assoc" / "assoc_nn.json"),
            "pipe_text_path": str(run_dir / "06_assoc" / "pipe_text.json"),
            "pipe_groups_path": str(run_dir / "06_assoc" / "pipe_groups.json"),
        }
    return out


def main():
    ap = argparse.ArgumentParser(description="exec_v1 — DXF → graph pipeline")
    ap.add_argument("--dxf", type=Path, required=True, help="입력 DXF 경로")
    ap.add_argument("--name", default=None, help="output 폴더 이름 (기본: <dxf basename>_<timestamp>)")
    ap.add_argument("--enable-vlm", action="store_true", help="m04 에 Qwen VLM 보강 단계 추가")
    ap.add_argument("--from", dest="from_stage", default=None, choices=STAGE_ORDER,
                    help="이 stage 부터 (이전 stage 산출물 캐시 재사용)")
    ap.add_argument("--only", default=None, choices=STAGE_ORDER,
                    help="이 stage 만 (이전 stage 산출물 필요)")
    # render 파라미터
    ap.add_argument("--render-height-in", type=float, default=40.0)
    ap.add_argument("--render-dpi", type=int, default=200)
    # detect 파라미터
    ap.add_argument("--detect-conf", type=float, default=0.25)
    ap.add_argument("--detect-iou", type=float, default=0.45)
    ap.add_argument("--detect-tile", type=int, default=1024)
    ap.add_argument("--detect-overlap", type=int, default=256)
    # text 파라미터
    ap.add_argument("--text-max-dist", type=float, default=200.0)
    # pipe 파라미터
    ap.add_argument("--pipe-eps-px", type=float, default=10.0)
    ap.add_argument("--pipe-snap-range", type=float, default=40.0)
    ap.add_argument("--pipe-min-length", type=float, default=3.0)
    # assoc 파라미터
    ap.add_argument("--assoc-tol-px", type=float, default=50.0)
    ap.add_argument("--assoc-pipe-text-dist", type=float, default=30.0)
    ap.add_argument("--union-eps-endpoint", type=float, default=10.0)
    ap.add_argument("--union-open-end-eps", type=float, default=25.0)
    args = ap.parse_args()

    if not args.dxf.exists():
        raise SystemExit(f"DXF 없음: {args.dxf}")

    print_env()
    run_dir = _make_run_dir(args.dxf.resolve(), args.name)
    print(f"\n=== run_dir: {run_dir} ===\n")

    # 이전 stage 산출물 복원 (--from / --only 케이스)
    prev = _load_existing_meta(run_dir)
    timings: dict = {}

    def _tick(stage: str, fn):
        t0 = time.time()
        print(f"\n--- {stage} ---")
        result = fn()
        dt = time.time() - t0
        timings[stage] = round(dt, 2)
        print(f"--- {stage} done ({dt:.1f}s) ---")
        return result

    # m01 render
    if _need("m01", args):
        prev["render"] = _tick("m01_render", lambda: m01_render.run(
            args.dxf, run_dir / "01_render",
            target_height_in=args.render_height_in, dpi=args.render_dpi))

    # m02 detect
    if _need("m02", args):
        prev["detect"] = _tick("m02_detect", lambda: m02_detect.run(
            prev["render"], CFG.detect_weights, run_dir / "02_detect",
            conf=args.detect_conf, iou=args.detect_iou,
            tile=args.detect_tile, overlap=args.detect_overlap))

    # m03 classify — cls_v2 (essential) weight 가 없으면 skip.
    # m06/m07 은 prev.get("classify") 로 None 안전 처리되어 있어 graph 자체는 정상 산출.
    # 단, essential 필터/표시는 빠짐 (port-based assoc 도 비활성).
    if _need("m03", args):
        if not CFG.ess_weights.exists():
            print(f"--- m03_classify ---")
            print(f"[m03] SKIPPED — ess_weights not found: {CFG.ess_weights}")
            print(f"[m03] essential 필터/표시 비활성. graph 는 정상 산출.")
            print(f"--- m03_classify done (0.0s) ---")
        else:
            prev["classify"] = _tick("m03_classify", lambda: m03_classify.run(
                prev["render"], prev["detect"],
                CFG.cls_weights, CFG.ess_weights, run_dir / "03_classify"))

    # m04 text_match (Qwen device 는 GPU 0 in current process — CUDA_VISIBLE_DEVICES 필터 후)
    if _need("m04", args):
        prev["text_match"] = _tick("m04_text_match", lambda: m04_text_match.run(
            prev["render"], prev["detect"], run_dir / "04_text_match",
            max_dist=args.text_max_dist,
            enable_vlm=args.enable_vlm,
            qwen_path=CFG.qwen_path,
            qwen_device="cuda:0"))  # CUDA_VISIBLE_DEVICES 가 이미 SEMES_GPU_DEVICE 로 매핑

    # m05 pipe_filter
    if _need("m05", args):
        prev["pipe_filter"] = _tick("m05_pipe_filter", lambda: m05_pipe_filter.run(
            prev["render"], prev["detect"], prev["text_match"],
            run_dir / "05_pipe",
            min_length_px=args.pipe_min_length,
            snap_range=args.pipe_snap_range, eps_px=args.pipe_eps_px))

    # m06 pipe_assoc
    if _need("m06", args):
        prev["pipe_assoc"] = _tick("m06_pipe_assoc", lambda: m06_pipe_assoc.run(
            prev["render"], prev["detect"], prev.get("classify"),
            prev["text_match"], prev["pipe_filter"], run_dir / "06_assoc",
            tol_px=args.assoc_tol_px,
            text_max_dist=args.assoc_pipe_text_dist,
            union_eps_endpoint=args.union_eps_endpoint,
            union_open_end_eps=args.union_open_end_eps))

    # m07 export
    if _need("m07", args):
        prev["export"] = _tick("m07_export", lambda: m07_export.run(
            prev, run_dir / "07_graph"))

    # run_meta
    (run_dir / "run_meta.json").write_text(json.dumps({
        "dxf_path": str(args.dxf.resolve()),
        "args": {k: str(v) if isinstance(v, Path) else v
                 for k, v in vars(args).items()},
        "timings_sec": timings,
        "config": {
            "gpu_device": CFG.gpu_device,
            "detect_weights": str(CFG.detect_weights),
            "cls_weights": str(CFG.cls_weights),
            "ess_weights": str(CFG.ess_weights),
            "qwen_path": CFG.qwen_path if args.enable_vlm else None,
        },
    }, ensure_ascii=False, indent=2))

    total = sum(timings.values())
    print(f"\n=== ALL DONE ({total:.1f}s total) ===")
    print(f"output: {run_dir}")
    if "export" in prev:
        s = prev["export"]["stats"]
        print(f"graph: nodes={prev.get('detect', {}).get('n_detections')} "
              f"edges={s.get('group_full', 0) + s.get('group_partial', 0) + s.get('group_orphan', 0)} "
              f"reach={s.get('reach_pct')}%")


if __name__ == "__main__":
    main()
