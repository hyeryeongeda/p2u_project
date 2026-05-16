#!/usr/bin/env python
"""v23 pipeline entry point — DXF/PDF/PNG → graph.json.

정식 패키지 (yh-ai 패턴) 의 CLI wrapper. 실제 흐름은 m7_orchestrator 에서.

CLI:
    python run.py --dxf input.dxf --name run01 --out-root ./out --device cuda:0
    python run.py --input input.pdf --name run01 --out-root ./out
    python run.py --input input.pdf --dxf companion.dxf --name run01 --out-root ./out  # 업그레이드
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
# AI/pipeline 을 sys.path 에 추가 → `from robust.m7_orchestrator import run_pipeline` 가능
sys.path.insert(0, str(HERE.parent))


def main() -> int:
    ap = argparse.ArgumentParser(description="v23 pipeline (TTA + vec_clf + connection)")
    ap.add_argument("--dxf", type=Path, help="입력 DXF (메인)")
    ap.add_argument("--input", type=Path, help="입력 PDF/PNG (raster 모드, --dxf 동반 시 vec_clf 활성)")
    ap.add_argument("--name", default="run", help="출력 폴더 이름")
    ap.add_argument("--out-root", type=Path, required=True, help="출력 루트")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--conf", type=float, default=0.20)
    ap.add_argument("--voters", type=int, default=2)
    ap.add_argument("--scales", type=str, default="1024,1280,1536,1920")
    ap.add_argument("--wbf-iou", type=float, default=0.55)
    ap.add_argument("--conn-threshold", type=int, default=180)
    ap.add_argument("--conn-dilate", type=int, default=4)
    ap.add_argument("--skip", action="append", default=[],
                    help="skip stage (e.g., --skip m5_viz). 여러 번 지정 가능.")
    args = ap.parse_args()

    if not args.dxf and not args.input:
        ap.error("--dxf 또는 --input 중 하나 필수")

    # 사전 검증
    if args.dxf and not args.dxf.exists():
        print(f"[v23] DXF not found: {args.dxf}", file=sys.stderr)
        return 2
    if args.input and not args.input.exists():
        print(f"[v23] input not found: {args.input}", file=sys.stderr)
        return 2

    out_dir = args.out_root / args.name
    print(f"[v23] input={args.input or args.dxf}")
    print(f"[v23] out={out_dir}")

    from robust.m7_orchestrator import run_pipeline
    run_pipeline(args, out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
