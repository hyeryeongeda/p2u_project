#!/usr/bin/env python
"""v22 pipeline entry point — DXF-native pipe/connection extraction.

정식 패키지 (yh-ai 패턴) 의 CLI wrapper. 실제 흐름은 m12_orchestrator 에서.

CLI:
    python run.py --dxf input.dxf --name run01 --out-root ./out --device cuda:0
    python run.py --dxf input.dxf ... --skip m6_cross_split  # 일부 단계 skip
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
AI_ROOT = HERE.parent.parent  # AI/
DEFAULT_MODELS_DIR = Path(os.environ.get("EXEC_V3_MODELS_DIR", str(AI_ROOT / "models")))
DEFAULT_WEIGHTS = DEFAULT_MODELS_DIR / "v22_overfit_v2.pt"
DEFAULT_DATA_YAML = HERE / "data.yaml"

# AI/pipeline 을 sys.path 에 추가 → `from baseline.m12_orchestrator import run_pipeline` 가능
sys.path.insert(0, str(HERE.parent))


def main() -> int:
    ap = argparse.ArgumentParser(description="v22 pipeline (DXF-native connection extraction)")
    ap.add_argument("--dxf", type=Path, required=True, help="입력 DXF 파일")
    ap.add_argument("--name", default="run", help="출력 폴더 이름")
    ap.add_argument("--out-root", type=Path, required=True, help="출력 루트")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--weights", type=Path, default=None,
                    help=f"detector weights override (default: {DEFAULT_WEIGHTS})")
    ap.add_argument("--data-yaml", type=Path, default=None,
                    help=f"class names yaml override (default: {DEFAULT_DATA_YAML})")
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--conf", type=float, default=0.30)
    ap.add_argument("--render-height-in", type=float, default=40.0)
    ap.add_argument("--render-dpi", type=int, default=200)
    ap.add_argument("--mask-extend-px", type=float, default=50.0)
    ap.add_argument("--snap-range-px", type=float, default=25.0)
    ap.add_argument("--chain-eps-px", type=float, default=10.0)
    ap.add_argument("--union-eps-endpoint", type=float, default=10.0)
    ap.add_argument("--union-t-thr-px", type=float, default=2.5)
    ap.add_argument("--union-open-end-eps", type=float, default=25.0)
    ap.add_argument("--assoc-tolerance-px", type=float, default=20.0)
    ap.add_argument("--skip", action="append", default=[],
                    help="skip stage (e.g., --skip m6_cross_split). 여러 번 지정 가능.")
    args = ap.parse_args()

    # default 채우기
    args.weights = args.weights or DEFAULT_WEIGHTS
    args.data_yaml = args.data_yaml or DEFAULT_DATA_YAML

    # 사전 검증
    if not args.weights.exists():
        print(f"[v22] weights not found: {args.weights}", file=sys.stderr)
        return 2
    if not args.data_yaml.exists():
        print(f"[v22] data.yaml not found: {args.data_yaml}", file=sys.stderr)
        return 2
    if not args.dxf.exists():
        print(f"[v22] DXF not found: {args.dxf}", file=sys.stderr)
        return 2

    out_dir = args.out_root / args.name

    print(f"[v22] dxf={args.dxf}")
    print(f"[v22] weights={args.weights}")
    print(f"[v22] out={out_dir}")

    from baseline.m12_orchestrator import run_pipeline
    run_pipeline(args, out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
