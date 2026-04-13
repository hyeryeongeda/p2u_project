"""Trainer registry — maps registry name → trainer class.

Each concrete trainer module is imported lazily inside ``get_trainer()``
to avoid loading heavy ML libraries (transformers, ultralytics, peft) at
package import time. This keeps ``python train.py list`` and ``--help``
fast and prevents import errors when optional deps are missing.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from trainers.base import (  # noqa: F401  re-export
    BaseTrainer,
    DataNotFoundError,
    NotInstalledError,
    TrainResult,
)

if TYPE_CHECKING:
    pass


# Registry name → (module path, class name) — string-based for lazy loading
_TRAINER_REGISTRY: dict[str, tuple[str, str]] = {
    "yolov8": ("trainers.yolo_trainer", "YOLOv8Trainer"),
    "yolo": ("trainers.yolo_trainer", "YOLOv8Trainer"),  # alias
    "trocr": ("trainers.trocr_trainer", "TrOCRTrainer"),
    "qwen_vl_lora": ("trainers.vlm_lora_trainer", "QwenVLLoRATrainer"),
    "vlm_lora": ("trainers.vlm_lora_trainer", "QwenVLLoRATrainer"),  # alias
    "relationformer": ("trainers.topology_trainer", "RelationformerTrainer"),
}


def get_trainer(name: str) -> BaseTrainer:
    """Instantiate a trainer by registry name.

    Lazy-imports the trainer module so missing optional deps don't break
    other trainers. Raises KeyError with a helpful list if name is unknown.
    """
    if name not in _TRAINER_REGISTRY:
        raise KeyError(
            f"Unknown trainer: {name!r}. "
            f"Available: {sorted(set(_TRAINER_REGISTRY.keys()))}"
        )
    module_path, class_name = _TRAINER_REGISTRY[name]
    import importlib
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    return cls()


def list_trainers() -> list[dict]:
    """Return all registered trainers with their availability status.

    Used by ``train.py list`` and the GUI Train tab to show install state.
    Each entry: {"name": str, "available": bool, "hint": str | None}
    """
    out: list[dict] = []
    seen: set[str] = set()
    for name, (module_path, class_name) in _TRAINER_REGISTRY.items():
        # Skip aliases (same module/class as already-listed entry)
        key = (module_path, class_name)
        if key in seen:
            continue
        seen.add(key)

        try:
            import importlib
            module = importlib.import_module(module_path)
            cls = getattr(module, class_name)
            inst = cls()
            available = inst.is_available()
            hint = getattr(cls, "install_hint", "") if not available else None
        except Exception as e:
            available = False
            hint = f"import failed: {type(e).__name__}: {e}"

        out.append({
            "name": name,
            "module_path": module_path,
            "class_name": class_name,
            "available": available,
            "hint": hint,
        })
    return out
