r"""경로 해석 centralize. 로컬(Windows worktree) / 서버(Linux) 모두 동작.

우선순위:
  1. 환경변수 (SEMES_ROOT, DXF_PATH, DICT_DIR)
  2. 자동 추론 (symbol_detect 의 상위 폴더들 탐색)
  3. 기본값

환경변수 세팅 예:
  export SEMES_ROOT=/path/to/semes
  export DXF_PATH=/path/to/semes/data/semes_data/DXF_from_cad/sample.dxf
"""
from __future__ import annotations

import os
from pathlib import Path

# symbol_detect/ (lib/ 의 부모)
SYMBOL_DETECT_ROOT = Path(__file__).resolve().parents[1]


def _resolve_semes_root() -> Path:
    """SEMES_ROOT 자동 추론. data/semes_data/DXF_from_cad 가 있는 디렉토리."""
    env = os.environ.get("SEMES_ROOT")
    if env:
        return Path(env).resolve()

    probe = Path("data") / "semes_data" / "DXF_from_cad"

    # symbol_detect 의 모든 상위 경로 훑기 (로컬 worktree / 서버 flat 모두 커버)
    chain: list[Path] = []
    p = SYMBOL_DETECT_ROOT
    for _ in range(10):
        chain.append(p)
        if p.parent == p:
            break
        p = p.parent

    # + 서버 규약 후보
    chain += [Path.home() / "GS-AI" / "semes", Path.home() / "semes"]

    for c in chain:
        try:
            if (c / probe).exists():
                return c.resolve()
        except OSError:
            continue
    return SYMBOL_DETECT_ROOT.parent.resolve()


SEMES_ROOT = _resolve_semes_root()

# DXF 입력
DXF_DIR = SEMES_ROOT / "data" / "semes_data" / "DXF_from_cad"
DXF_PATH = Path(os.environ.get("DXF_PATH", DXF_DIR / "SSAFY학습용데이터(2).dxf"))

# 심볼 딕셔너리 (엑셀 추출)
DICT_DIR = Path(os.environ.get("DICT_DIR", SEMES_ROOT / "data" / "dictionary"))

# symbol_detect 내부 산출물 디렉토리
DATA_DIR = SYMBOL_DETECT_ROOT / "data"
FULL_DIR = DATA_DIR / "full"
IMG_DIR = DATA_DIR / "images"
LBL_DIR = DATA_DIR / "labels"
OVL_DIR = DATA_DIR / "overlays"

# 합성 데이터 (copy-paste augmentation) — 실제와 물리적으로 분리.
# 학습 시 YOLO data.yaml 의 train 리스트에 둘 다 등록하여 merge.
SYNTH_DIR = DATA_DIR / "synth"
SYNTH_IMG_DIR = SYNTH_DIR / "images"
SYNTH_LBL_DIR = SYNTH_DIR / "labels"
SYNTH_OVL_DIR = SYNTH_DIR / "overlays"

# 실 도면 랜덤 크롭 증강 (DXF1/2/3 에서 무작위로 1024 타일 추출)
REAL_RANDOM_DIR = DATA_DIR / "real_random"
REAL_RANDOM_IMG_DIR = REAL_RANDOM_DIR / "images"
REAL_RANDOM_LBL_DIR = REAL_RANDOM_DIR / "labels"
REAL_RANDOM_OVL_DIR = REAL_RANDOM_DIR / "overlays"

TPL_DIR = SYMBOL_DETECT_ROOT / "templates"
CFG_DIR = SYMBOL_DETECT_ROOT / "configs"
RUNS_DIR = SYMBOL_DETECT_ROOT / "runs"
MODELS_DIR = SYMBOL_DETECT_ROOT / "models"


def ensure_dirs():
    """산출물 폴더 생성."""
    for d in (FULL_DIR, IMG_DIR / "train", IMG_DIR / "val",
              LBL_DIR / "train", LBL_DIR / "val",
              OVL_DIR / "train", OVL_DIR / "val",
              SYNTH_IMG_DIR / "train", SYNTH_LBL_DIR / "train",
              SYNTH_OVL_DIR / "train",
              TPL_DIR, RUNS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def print_env():
    """현재 경로 설정 출력 (디버그)."""
    print("[paths]")
    print(f"  SYMBOL_DETECT_ROOT = {SYMBOL_DETECT_ROOT}")
    print(f"  SEMES_ROOT         = {SEMES_ROOT}")
    print(f"  DXF_PATH           = {DXF_PATH}  (exists={DXF_PATH.exists()})")
    print(f"  DICT_DIR           = {DICT_DIR}  (exists={DICT_DIR.exists()})")


if __name__ == "__main__":
    print_env()
