"""exec_v1 — 환경변수 기반 설정 로더 + sys.path 부트스트랩.

다른 머신 포팅 시 .env 파일만 맞추면 됨. .env.example 참조.

환경변수 (전부 optional, 합리적 기본값):
    SEMES_GPU_DEVICE       — CUDA device index (기본 "0"). 모든 자식 프로세스에 전파.
    SEMES_OUTPUT_DIR       — 산출물 루트 (기본 exec_v1/runs).
    SEMES_MODELS_DIR       — YOLO .pt 디렉터리 (기본 exec_v1/models).
    SEMES_DETECT_WEIGHTS   — 검출 모델 .pt path (기본 $SEMES_MODELS_DIR/symbol_detect_v7.pt).
    SEMES_CLS_WEIGHTS      — 7-class 분류 .pt    (기본 $SEMES_MODELS_DIR/symbol_cls_v1.pt).
    SEMES_ESS_WEIGHTS      — essential 분류 .pt  (기본 $SEMES_MODELS_DIR/symbol_essential_v2.pt).
    SEMES_QWEN_PATH        — Qwen VLM (HF id 또는 로컬 경로). 기본 "Qwen/Qwen2.5-VL-72B-Instruct".

사용:
    from config import CFG
    CFG.detect_weights, CFG.gpu_device, CFG.output_dir
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

EXEC_ROOT = Path(__file__).resolve().parent
PKG_ROOT = EXEC_ROOT / "_pkg"


def _load_dotenv() -> None:
    """exec_v1/.env 파일이 있으면 환경변수로 로드 (간단 파서, python-dotenv 의존 없음)."""
    f = EXEC_ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        # ${VAR} 단순 치환
        if "${" in v:
            for tk, tv in os.environ.items():
                v = v.replace(f"${{{tk}}}", tv)
        os.environ.setdefault(k, v)


def _bootstrap_pkg_paths() -> None:
    """bundled lib 디렉터리들을 sys.path 에 추가. import 'dxf_render' 등이 그대로 동작."""
    for sub in ("sd", "sc", "tm", "pc"):
        p = PKG_ROOT / sub
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


@dataclass(frozen=True)
class Config:
    gpu_device: str
    output_dir: Path
    models_dir: Path
    detect_weights: Path
    cls_weights: Path
    ess_weights: Path
    qwen_path: str

    def env_for_subprocess(self) -> dict:
        """자식 프로세스에 GPU 강제용 환경변수 반환."""
        env = os.environ.copy()
        env["CUDA_VISIBLE_DEVICES"] = self.gpu_device
        return env

    def apply_gpu_to_current_process(self) -> None:
        """현재 프로세스의 CUDA 가시성 제한. ultralytics import 전에 호출."""
        os.environ["CUDA_VISIBLE_DEVICES"] = self.gpu_device


def _load() -> Config:
    _load_dotenv()
    _bootstrap_pkg_paths()

    gpu = os.environ.get("SEMES_GPU_DEVICE", "0")
    output_dir = Path(os.environ.get("SEMES_OUTPUT_DIR", EXEC_ROOT / "runs"))
    models_dir = Path(os.environ.get("SEMES_MODELS_DIR", EXEC_ROOT / "models"))
    detect = Path(os.environ.get("SEMES_DETECT_WEIGHTS", models_dir / "symbol_detect_v7.pt"))
    cls = Path(os.environ.get("SEMES_CLS_WEIGHTS", models_dir / "symbol_cls_v1.pt"))
    ess = Path(os.environ.get("SEMES_ESS_WEIGHTS", models_dir / "symbol_essential_v2.pt"))
    qwen = os.environ.get("SEMES_QWEN_PATH", "Qwen/Qwen2.5-VL-72B-Instruct")

    return Config(
        gpu_device=gpu,
        output_dir=output_dir.resolve(),
        models_dir=models_dir.resolve(),
        detect_weights=detect.resolve(),
        cls_weights=cls.resolve(),
        ess_weights=ess.resolve(),
        qwen_path=qwen,
    )


CFG = _load()


def print_env() -> None:
    print("[exec_v1 config]")
    print(f"  EXEC_ROOT          = {EXEC_ROOT}")
    print(f"  SEMES_GPU_DEVICE   = {CFG.gpu_device}")
    print(f"  SEMES_OUTPUT_DIR   = {CFG.output_dir}")
    print(f"  SEMES_MODELS_DIR   = {CFG.models_dir}")
    print(f"  detect_weights     = {CFG.detect_weights}  exists={CFG.detect_weights.exists()}")
    print(f"  cls_weights        = {CFG.cls_weights}  exists={CFG.cls_weights.exists()}")
    print(f"  ess_weights        = {CFG.ess_weights}  exists={CFG.ess_weights.exists()}")
    print(f"  qwen_path          = {CFG.qwen_path}")


if __name__ == "__main__":
    print_env()
