"""모델 엔진 레지스트리.

신규 엔진 추가:
    1. engines/<name>.py — InferenceEngine 구현
    2. REGISTRY 에 등록
    3. (필요 시) config.py 의 settings 에 weight/path 추가

운영 엔진 (선택지):
    - pid  : PID DXF vector 파이프라인 (4-weight 세트, exec_v3 이식). 디폴트.
    - v22  : v22-overfit-v2 detector + DXF-native pipe extraction (skeleton 단계).
    - v23  : v23-kfold detector + Phase 3 vector classifier (skeleton 단계).
    - yh   : YH-Ai DXF deterministic + AI fallback (skeleton 단계).
    - omni : DXF/DWG/PDF(벡터·이미지)/JPG/PNG/TIFF 통합. v23-kfold raster
             + PaddleOCR + skeleton 연결. raster 경로 단일화 (모든 입력 PNG normalize).

V21 엔진 (raster YOLO+SAHI+PaddleOCR) 은 코드는 보존하되 REGISTRY 미등록 →
API/UI 노출 안 함. 입력 포맷은 DXF/DWG 만 지원.
"""
from __future__ import annotations

from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat
from .omni import OmniEngine
from .pid import PIDEngine
from .v22_overfit import V22OverfitEngine
from .v23_ood import V23OodEngine
from .yh import YHEngine

# 엔진 인스턴스 — worker 내에서 재사용.
# 무거운 자원 (YOLO/PaddleOCR/transformer) 은 각 엔진이 lazy 로 잡음.
REGISTRY: dict[str, InferenceEngine] = {
    PIDEngine.name: PIDEngine(),
    V22OverfitEngine.name: V22OverfitEngine(),
    V23OodEngine.name: V23OodEngine(),
    YHEngine.name: YHEngine(),
    OmniEngine.name: OmniEngine(),
}

DEFAULT_ENGINE = PIDEngine.name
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

    pid/v22/v23 모두 DXF/DWG 만 지원하므로 raster 입력은 거부됨 (업로드 단에서 차단 권장).
    명시 engine 이 없으면 DEFAULT_ENGINE (pid) 사용.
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
        [{"name": "pid", "weights": "symbol_detect_v9.pt",
          "weight_files": ["symbol_detect_v9.pt", "symbol_essential_v2_yolov8x.pt",
                           "cls_v3_valve_binary.pt", "cls_v5_fine.pt"],
          "supported_inputs": ["DWG","DXF"], "default": true},
         {"name": "v22", "weights": "v22_overfit_v2.pt",
          "weight_files": ["v22_overfit_v2.pt"],
          "supported_inputs": ["DWG","DXF"]},
         {"name": "v23", "weights": "v23_kfold_f1.pt",
          "weight_files": ["v23_kfold_f1.pt", "vec_clf_phase3.pt"],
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
