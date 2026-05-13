"""모델 엔진 레지스트리.

신규 엔진 추가:
    1. engines/<name>.py — InferenceEngine 구현
    2. REGISTRY 에 등록
    3. (필요 시) config.py 의 settings 에 weight/path 추가
"""
from __future__ import annotations

from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat
from .pid import PIDEngine
from .v21 import V21Engine

# 엔진 인스턴스 — worker 내에서 재사용.
# 무거운 자원 (YOLO/PaddleOCR) 은 각 엔진이 lazy 로 잡음.
REGISTRY: dict[str, InferenceEngine] = {
    V21Engine.name: V21Engine(),
    PIDEngine.name: PIDEngine(),
}

DEFAULT_ENGINE = V21Engine.name
VECTOR_INPUT_DEFAULT_ENGINE = PIDEngine.name
VECTOR_INPUT_FORMATS = {"DXF", "DWG"}


def get_engine(name: str | None) -> InferenceEngine:
    """name=None 또는 알 수 없는 이름 → DEFAULT_ENGINE."""
    if not name:
        return REGISTRY[DEFAULT_ENGINE]
    eng = REGISTRY.get(name)
    if eng is None:
        raise ValueError(
            f"unknown engine: {name!r} (available: {sorted(REGISTRY)})"
        )
    return eng


def resolve_engine_name(name: str | None, input_format: str | None = None) -> str:
    """Return the effective engine id for a request.

    Raster/PDF/image inputs keep the global default (v21). DXF/DWG inputs default
    to the vector PID engine so API clients do not need to know engine internals.
    Callers can still explicitly request v21 when they need the raster path.
    """
    if name:
        if name not in REGISTRY:
            raise ValueError(
                f"unknown engine: {name!r} (available: {sorted(REGISTRY)})"
            )
        return name
    if (input_format or "").upper() in VECTOR_INPUT_FORMATS:
        return VECTOR_INPUT_DEFAULT_ENGINE
    return DEFAULT_ENGINE


def get_engine_for_input(name: str | None, input_format: str | None) -> InferenceEngine:
    """Resolve default routing and return the engine instance."""
    return REGISTRY[resolve_engine_name(name, input_format)]


def list_engines() -> list[dict]:
    """API 노출용 — 엔진 메타 + 호환 input_format 매트릭스.

    예:
        [{"name": "v21", "weights": "v21_best.pt",
         "weight_files": ["v21_best.pt"],
          "supported_inputs": ["DXF","DWG","JPEG","JPG","PDF","PNG","TIF","TIFF"]},
         {"name": "pid", "weights": "symbol_detect_v9.pt",
          "weight_files": ["symbol_detect_v9.pt", "symbol_essential_v2_yolov8x.pt",
                           "cls_v3_valve_binary.pt", "cls_v5_fine.pt"],
          "supported_inputs": ["DWG","DXF"]}]
    """
    return [
        {
            "name": e.name,
            "weights": e.weights_filename,
            "weight_files": list(e.weights_filenames),
            "required_weight_files": list(e.required_weights_filenames),
            "supported_inputs": sorted(e.supported_inputs),
            "default": e.name == DEFAULT_ENGINE,
        }
        for e in REGISTRY.values()
    ]


__all__ = [
    "InferenceEngine",
    "ProgressCb",
    "UnsupportedInputFormat",
    "REGISTRY",
    "DEFAULT_ENGINE",
    "VECTOR_INPUT_DEFAULT_ENGINE",
    "VECTOR_INPUT_FORMATS",
    "get_engine",
    "get_engine_for_input",
    "resolve_engine_name",
    "list_engines",
]
