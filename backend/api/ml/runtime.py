"""Worker 부팅 시 1회 환경 측정 + pp 호출 인자 추천.

설정값 (`ML_DEVICE`, batch, slice 크기) 을 .env 에 박아두면 GPU 있는 머신/없는 머신
사이에 환경 일관성이 깨진다. worker 부팅 직후 자동 측정해서 module-global 에 캐시,
모든 task 가 거기서 읽는 구조.

settings.* 의 override 가 있으면 measured 값보다 우선.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, asdict
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Runtime:
    device: str               # "cuda:0" | "cpu"
    n_gpu: int
    gpu_names: list[str]
    vram_mb: list[int]        # per device
    cpu_cores: int
    ram_mb: int

    # pp 호출 인자 (휴리스틱)
    small_slice: int          # SAHI 타일 크기
    large_imgsz: int          # 1차 detect imgsz
    base_conf: float          # YOLO base confidence
    use_gpu_ocr: bool         # PaddleOCR GPU 활성

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _detect_torch() -> tuple[bool, int, list[str], list[int]]:
    """torch import 실패해도 안전. CPU-only 환경 (web 컨테이너) 에서도 import 됨."""
    try:
        import torch
    except ImportError:
        return False, 0, [], []
    if not torch.cuda.is_available():
        return False, 0, [], []
    n = torch.cuda.device_count()
    names = [torch.cuda.get_device_name(i) for i in range(n)]
    vram = [torch.cuda.get_device_properties(i).total_memory // (1024 * 1024)
            for i in range(n)]
    return True, n, names, vram


def _detect_psutil() -> tuple[int, int]:
    cpu = os.cpu_count() or 1
    try:
        import psutil
        ram = psutil.virtual_memory().total // (1024 * 1024)
    except ImportError:
        ram = 0
    return cpu, ram


def _heuristic_args(vram_mb: int) -> tuple[int, int, float, bool]:
    """VRAM 기반 추천. 실측 후 보정 권장.

    pp/PORTING.md §9 의 OOM 폴백 가이드 ("--small-slice 768 또는 --device cpu") 반영.
    """
    if vram_mb >= 12000:
        return 1024, 1280, 0.20, True       # 권장
    if vram_mb >= 8000:
        return 1024, 1280, 0.20, True       # 정상
    if vram_mb >= 4000:
        return 768, 1024, 0.20, True        # 작은 GPU — slice 축소
    if vram_mb > 0:
        return 640, 960, 0.25, False        # 매우 작은 GPU — OCR 도 CPU
    return 640, 960, 0.25, False            # CPU-only — 모든 부분 축소


def detect() -> Runtime:
    """현재 머신을 측정해서 Runtime 반환. 매 호출마다 측정 (보통 init() 한 번).
    """
    has_cuda, n_gpu, names, vram = _detect_torch()
    cpu, ram = _detect_psutil()

    primary_vram = vram[0] if vram else 0
    slice_, imgsz, conf, ocr_gpu = _heuristic_args(primary_vram)

    # config override (있으면 우선)
    from config import settings
    device = settings.ML_DEVICE if has_cuda else "cpu"

    return Runtime(
        device=device,
        n_gpu=n_gpu,
        gpu_names=names,
        vram_mb=vram,
        cpu_cores=cpu,
        ram_mb=ram,
        small_slice=slice_,
        large_imgsz=imgsz,
        base_conf=conf,
        use_gpu_ocr=ocr_gpu and has_cuda,
    )


# module-global cache
RUNTIME: Runtime | None = None


def init() -> Runtime:
    """worker 부팅 시 1회 호출. 이후 get() 으로 재사용."""
    global RUNTIME
    if RUNTIME is None:
        RUNTIME = detect()
        logger.info("runtime detected: %s", RUNTIME.to_dict())
    return RUNTIME


def get() -> Runtime:
    """이미 init() 된 RUNTIME 을 반환. web 컨테이너에서는 init() 을 안 부르므로
    필요 시 (예: /health/ready) 즉석 measure.
    """
    if RUNTIME is None:
        return detect()
    return RUNTIME
