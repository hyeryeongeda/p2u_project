"""M4 symbol detection wrappers — YOLOv8, GroundingDINO, and stubs."""
from __future__ import annotations

import time
from typing import Any

import experiments._bootstrap  # noqa: F401  ensures mockup on sys.path

from registry.base import (
    BaseDetector,
    DetectionResult,
    NotInstalledError,
    RunMeta,
)


# ---------------------------------------------------------------------------
# YOLOv8 — uses ultralytics directly so we can grid imgsz/iou/conf
# ---------------------------------------------------------------------------


class YOLOv8Detector(BaseDetector):
    name = "yolov8"

    def __init__(self) -> None:
        self.model: Any = None
        self.weights: str | None = None
        self.device: str = "cpu"

    def is_available(self) -> bool:
        try:
            import ultralytics  # noqa: F401
            return True
        except ImportError:
            return False

    def load(self, weights: str | None = None, device: str = "cuda", **kwargs: Any) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise NotInstalledError(
                "ultralytics not installed. Install with: pip install ultralytics"
            ) from e
        if not weights:
            raise ValueError("YOLOv8Detector.load requires a weights path")
        self.weights = weights
        self.device = device
        self.model = YOLO(weights)

    def predict(
        self,
        image_path: str,
        conf_threshold: float = 0.25,
        nms_iou: float = 0.5,
        imgsz: int = 640,
        **kwargs: Any,
    ) -> DetectionResult:
        if self.model is None:
            raise RuntimeError("YOLOv8Detector.predict called before load")

        t0 = time.perf_counter()
        results = self.model.predict(
            source=image_path,
            conf=conf_threshold,
            iou=nms_iou,
            imgsz=imgsz,
            device=self.device,
            verbose=False,
        )
        elapsed = time.perf_counter() - t0

        boxes: list[dict] = []
        image_size = (0, 0)
        for r in results:
            if hasattr(r, "orig_shape"):
                h, w = r.orig_shape[:2]
                image_size = (int(w), int(h))
            if r.boxes is None:
                continue
            for box in r.boxes:
                xyxy = box.xyxy[0].cpu().numpy()
                cls_id = int(box.cls[0].cpu().numpy())
                cls_name = self.model.names.get(cls_id, str(cls_id)) \
                    if hasattr(self.model.names, "get") else str(cls_id)
                conf = float(box.conf[0].cpu().numpy())
                boxes.append({
                    "class_id": cls_id,
                    "class_name": cls_name,
                    "bbox_xyxy": [float(xyxy[0]), float(xyxy[1]),
                                  float(xyxy[2]), float(xyxy[3])],
                    "confidence": conf,
                })

        return DetectionResult(
            boxes=boxes,
            image_size=image_size,
            meta=RunMeta(
                model_name=self.name,
                params={"conf_threshold": conf_threshold, "nms_iou": nms_iou, "imgsz": imgsz},
                inference_time_s=elapsed,
                device=self.device,
            ),
        )


# ---------------------------------------------------------------------------
# GroundingDINO — delegates to mockup module which already has M4-b filter
# ---------------------------------------------------------------------------


class GroundingDINODetector(BaseDetector):
    name = "grounding_dino"

    def __init__(self) -> None:
        self.device: str = "cpu"
        self._loaded: bool = False
        self.text_prompt: list[str] | str | None = None
        self.box_threshold: float = 0.35
        self.text_threshold: float = 0.25
        self.max_area_ratio: float = 0.5
        self.max_label_words: int = 3

    def is_available(self) -> bool:
        try:
            import transformers  # noqa: F401
            return True
        except ImportError:
            return False

    def load(
        self,
        weights: str | None = None,
        device: str = "cuda",
        text_prompt: list[str] | str | None = None,
        box_threshold: float = 0.35,
        text_threshold: float = 0.25,
        max_area_ratio: float = 0.5,
        max_label_words: int = 3,
        **kwargs: Any,
    ) -> None:
        try:
            import transformers  # noqa: F401
        except ImportError as e:
            raise NotInstalledError(
                "transformers not installed. Install with: pip install transformers"
            ) from e
        self.device = device
        self.text_prompt = text_prompt
        self.box_threshold = box_threshold
        self.text_threshold = text_threshold
        self.max_area_ratio = max_area_ratio
        self.max_label_words = max_label_words
        self._loaded = True
        # Heavy HF model is loaded lazily on first predict() inside the mockup function

    def predict(
        self,
        image_path: str,
        conf_threshold: float | None = None,
        nms_iou: float | None = None,
        imgsz: int | None = None,
        **kwargs: Any,
    ) -> DetectionResult:
        if not self._loaded:
            raise RuntimeError("GroundingDINODetector.predict called before load")

        # Allow grid hyperparams to override load-time defaults
        box_threshold = float(conf_threshold) if conf_threshold is not None else self.box_threshold
        text_threshold = self.text_threshold

        prompts = self.text_prompt
        if isinstance(prompts, str):
            prompts = [p.strip() for p in prompts.replace(".", ",").split(",") if p.strip()]

        try:
            from modules.m4_grounding_dino import detect_symbols_grounding_dino  # type: ignore
        except ImportError as e:
            raise NotInstalledError(
                f"Failed to import mockup grounding_dino module: {e}"
            ) from e

        t0 = time.perf_counter()
        try:
            symbols, model_info = detect_symbols_grounding_dino(
                image_path=image_path,
                prompts=prompts,
                box_threshold=box_threshold,
                text_threshold=text_threshold,
                device=self.device if self.device != "cuda" else None,
                max_area_ratio=self.max_area_ratio,
                max_label_words=self.max_label_words,
            )
        except (ConnectionError, OSError) as e:
            # HF download failure → degrade gracefully
            raise NotInstalledError(
                f"GroundingDINO model download failed: {e}. "
                "Check internet connectivity or HuggingFace cache."
            ) from e
        elapsed = time.perf_counter() - t0

        # Read original image to capture size
        image_size = (0, 0)
        try:
            from modules.utils import load_image_as_bgr  # type: ignore
            img = load_image_as_bgr(image_path)
            if img is not None:
                h, w = img.shape[:2]
                image_size = (int(w), int(h))
        except Exception:
            pass

        boxes: list[dict] = []
        for s in symbols:
            bb = s.get("bbox", {})
            x1 = float(bb.get("x", 0))
            y1 = float(bb.get("y", 0))
            x2 = x1 + float(bb.get("width", 0))
            y2 = y1 + float(bb.get("height", 0))
            boxes.append({
                "class_id": int(s.get("class_id", -1)),
                "class_name": str(s.get("class", "")),
                "bbox_xyxy": [x1, y1, x2, y2],
                "confidence": float(s.get("confidence", 0.0)),
            })

        return DetectionResult(
            boxes=boxes,
            image_size=image_size,
            meta=RunMeta(
                model_name=self.name,
                params={
                    "box_threshold": box_threshold,
                    "text_threshold": text_threshold,
                    "max_area_ratio": self.max_area_ratio,
                    "max_label_words": self.max_label_words,
                    "text_prompt": prompts,
                    "model_info": model_info,
                },
                inference_time_s=elapsed,
                device=self.device,
            ),
        )


# ---------------------------------------------------------------------------
# Stubs for unavailable detectors
# ---------------------------------------------------------------------------


class _StubDetector(BaseDetector):
    install_hint: str = ""

    def is_available(self) -> bool:
        return False

    def load(self, weights: str | None = None, device: str = "cuda", **kwargs: Any) -> None:
        raise NotInstalledError(self.install_hint)

    def predict(self, image_path: str, conf_threshold: float = 0.25, **kwargs: Any) -> DetectionResult:
        raise NotInstalledError(self.install_hint)


class Detectron2Detector(_StubDetector):
    name = "detectron2"
    install_hint = (
        "detectron2 not installed. Install with: "
        "pip install 'git+https://github.com/facebookresearch/detectron2.git'"
    )


class DETRDetector(_StubDetector):
    name = "detr"
    install_hint = (
        "DETR wrapper not implemented yet. transformers DETR model is available "
        "but no fine-tuned P&ID weights ship with this repo."
    )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


DETECTOR_REGISTRY: dict[str, type[BaseDetector]] = {
    "yolov8": YOLOv8Detector,
    "yolov8n": YOLOv8Detector,
    "grounding_dino": GroundingDINODetector,
    "detectron2": Detectron2Detector,
    "detr": DETRDetector,
}


def get_detector(name: str) -> BaseDetector:
    if name not in DETECTOR_REGISTRY:
        raise KeyError(
            f"Unknown detector: {name}. Available: {sorted(DETECTOR_REGISTRY.keys())}"
        )
    return DETECTOR_REGISTRY[name]()


def list_detectors() -> list[dict]:
    out = []
    for name, cls in DETECTOR_REGISTRY.items():
        try:
            inst = cls()
            available = inst.is_available()
            hint = getattr(cls, "install_hint", "")
        except Exception as e:
            available = False
            hint = str(e)
        out.append({
            "name": name,
            "available": available,
            "hint": hint if not available else None,
        })
    return out
