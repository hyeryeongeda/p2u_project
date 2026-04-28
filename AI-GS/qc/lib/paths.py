r"""QC 도구가 가리키는 데이터 경로.

데이터 root 결정 우선순위:
    1. 환경변수 SYMBOL_DETECT_ROOT
    2. 아래 DEFAULT_ROOT 상수 (각자 환경 맞게 직접 수정)

데이터 폴더 구조 (이 root 기준):
    <root>/data/
        full/                                  (참고용 풀 PNG)
        train/{images,labels,overlays}/<source>/    source = real / real_random / synth
        val/{images,labels,overlays}/<source>/      source = real / real_random
"""
from __future__ import annotations

import os
from pathlib import Path

# ── 데이터 root 직접 지정 ────────────────────────────────
# 본인 환경에 맞게 이 한 줄만 바꾸면 됨.
DEFAULT_ROOT = Path(r"C:\Users\SSAFY\Desktop\semes\symbol_detect")


def _resolve_root() -> Path:
    env = os.environ.get("SYMBOL_DETECT_ROOT")
    if env:
        return Path(env).resolve()
    return DEFAULT_ROOT.resolve()


SYMBOL_DETECT_ROOT = _resolve_root()
DATA_DIR = SYMBOL_DETECT_ROOT / "data"
FULL_DIR = DATA_DIR / "full"

# ── 레이아웃: data/{train,val}/{images,labels,overlays}/<source>/ ──
TRAIN_DIR = DATA_DIR / "train"
VAL_DIR = DATA_DIR / "val"

TRAIN_IMG_DIR = TRAIN_DIR / "images"
TRAIN_LBL_DIR = TRAIN_DIR / "labels"
TRAIN_OVL_DIR = TRAIN_DIR / "overlays"
VAL_IMG_DIR = VAL_DIR / "images"
VAL_LBL_DIR = VAL_DIR / "labels"
VAL_OVL_DIR = VAL_DIR / "overlays"

# ── 소스별 ───────────────────────────────────────────────
REAL_TRAIN_IMG = TRAIN_IMG_DIR / "real"
REAL_TRAIN_LBL = TRAIN_LBL_DIR / "real"
REAL_TRAIN_OVL = TRAIN_OVL_DIR / "real"

REAL_RANDOM_TRAIN_IMG = TRAIN_IMG_DIR / "real_random"
REAL_RANDOM_TRAIN_LBL = TRAIN_LBL_DIR / "real_random"
REAL_RANDOM_TRAIN_OVL = TRAIN_OVL_DIR / "real_random"

SYNTH_TRAIN_IMG = TRAIN_IMG_DIR / "synth"
SYNTH_TRAIN_LBL = TRAIN_LBL_DIR / "synth"
SYNTH_TRAIN_OVL = TRAIN_OVL_DIR / "synth"

REAL_VAL_IMG = VAL_IMG_DIR / "real"
REAL_VAL_LBL = VAL_LBL_DIR / "real"
REAL_VAL_OVL = VAL_OVL_DIR / "real"

REAL_RANDOM_VAL_IMG = VAL_IMG_DIR / "real_random"
REAL_RANDOM_VAL_LBL = VAL_LBL_DIR / "real_random"
REAL_RANDOM_VAL_OVL = VAL_OVL_DIR / "real_random"


def print_env():
    """현재 경로 설정 출력 (디버그용)."""
    print("[paths]")
    print(f"  SYMBOL_DETECT_ROOT = {SYMBOL_DETECT_ROOT}  (exists={SYMBOL_DETECT_ROOT.exists()})")
    print(f"  DATA_DIR           = {DATA_DIR}  (exists={DATA_DIR.exists()})")
    for d in [REAL_TRAIN_IMG, REAL_VAL_IMG,
              REAL_RANDOM_TRAIN_IMG, REAL_RANDOM_VAL_IMG,
              SYNTH_TRAIN_IMG]:
        n = len(list(d.glob("*.png"))) if d.exists() else 0
        print(f"  {d.relative_to(SYMBOL_DETECT_ROOT)}  ({n} png)")


if __name__ == "__main__":
    print_env()
