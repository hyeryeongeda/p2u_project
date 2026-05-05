"""ML 모델 로더.

worker 부팅 시 weight 존재/로딩 가능성을 검증해 module-global 에 메타정보를 저장.
실제 추론은 pp 의 `pipeline_extract` 함수들이 매 호출 시 weight 경로를 다시 읽는 구조라,
여기서 모델 객체를 캐시해 재사용하지는 않는다 (pp 코드 수정 회피).

대신:
- weight 파일 존재 + 읽기 가능 + sha256 기록
- /health/ready 가 model_loaded 여부 확인할 때 이 메타를 봄
- 추론 task 직전에 `ensure_loaded()` 호출해 검증된 경로만 pp 에 전달
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class ModelMeta:
    """싱글톤. boot 시 채워지고 이후 read-only 로 다룸."""

    weights_path: Path | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    loaded_at: str | None = None
    device: str | None = None
    error: str | None = None

    @classmethod
    def is_ready(cls) -> bool:
        return cls.weights_path is not None and cls.error is None

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        return {
            "weights_path": str(cls.weights_path) if cls.weights_path else None,
            "weights_name": cls.weights_path.name if cls.weights_path else None,
            "sha256": cls.sha256,
            "size_bytes": cls.size_bytes,
            "loaded_at": cls.loaded_at,
            "device": cls.device,
            "error": cls.error,
        }


def _sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def load(weights_path: Path, device: str) -> ModelMeta:
    """weight 파일 검증 + sha256 + 한 번 모델 인스턴스화로 로드 가능성 검증.

    YOLO 모델 자체는 로드 후 free 해서 메모리 점유 안 함 (pp 가 매번 다시 로드).
    여기서는 "weight 가 정상이고 ultralytics 가 읽을 수 있다" 는 검증만.
    """
    if not weights_path.exists():
        ModelMeta.error = f"weight not found: {weights_path}"
        logger.error(ModelMeta.error)
        return ModelMeta

    try:
        # ultralytics 가 weight 를 정상 파싱하는지 한 번 시도. SAHI 는 내부적으로 ultralytics 를 씀.
        # 매 task 가 다시 로드하므로 여기서는 객체를 보관하지 않음.
        from ultralytics import YOLO
        _probe = YOLO(str(weights_path))
        # device 이동까지는 안 함 — 첫 추론 때 이동.
        del _probe
    except Exception as e:
        ModelMeta.error = f"failed to load: {type(e).__name__}: {str(e)[:200]}"
        logger.exception("model load probe failed")
        return ModelMeta

    ModelMeta.weights_path = weights_path
    ModelMeta.sha256 = _sha256(weights_path)
    ModelMeta.size_bytes = weights_path.stat().st_size
    ModelMeta.loaded_at = datetime.now(timezone.utc).isoformat()
    ModelMeta.device = device
    ModelMeta.error = None
    logger.info(
        "model probe OK: %s (%.1f MB, sha256=%s..., device=%s)",
        weights_path.name, ModelMeta.size_bytes / (1024 * 1024),
        ModelMeta.sha256[:12], device,
    )
    return ModelMeta


def ensure_loaded() -> Path:
    """추론 직전 호출. weight 메타가 없으면 즉석 로드 시도, 그래도 실패면 raise."""
    if not ModelMeta.is_ready():
        from config import settings
        from ml import runtime
        rt = runtime.get()
        load(settings.PP_WEIGHTS, rt.device)
        if not ModelMeta.is_ready():
            raise RuntimeError(f"model not ready: {ModelMeta.error}")
    assert ModelMeta.weights_path is not None
    return ModelMeta.weights_path


# 옛 인터페이스 호환 — 일부 코드가 model_loader.version 을 참조함 (services/inference_service.py).
class _LegacyAdapter:
    @property
    def version(self) -> str | None:
        if ModelMeta.weights_path is None:
            return None
        return ModelMeta.weights_path.stem  # 예: "v21_best"

    def is_ready(self) -> bool:
        return ModelMeta.is_ready()


model_loader = _LegacyAdapter()
