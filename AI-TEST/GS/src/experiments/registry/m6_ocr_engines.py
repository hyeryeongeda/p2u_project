"""M6 OCR wrappers — EasyOCR (mockup) and stubs."""
from __future__ import annotations

import time
from typing import Any

import experiments._bootstrap  # noqa: F401

from registry.base import (
    BaseOCR,
    NotInstalledError,
    OCRResult,
    RunMeta,
)


class EasyOCREngine(BaseOCR):
    """Wraps mockup.modules.m6_ocr.detect_text."""

    name = "easyocr"

    def __init__(self) -> None:
        self.use_gpu: bool = True
        self.languages: list[str] = ["en"]
        self._loaded = False

    def is_available(self) -> bool:
        try:
            import easyocr  # noqa: F401
            return True
        except ImportError:
            return False

    def load(
        self,
        languages: list[str] | None = None,
        use_gpu: bool = True,
        **kwargs: Any,
    ) -> None:
        try:
            import easyocr  # noqa: F401
        except ImportError as e:
            raise NotInstalledError(
                "easyocr not installed. Install with: pip install easyocr"
            ) from e
        self.languages = list(languages) if languages else ["en"]
        self.use_gpu = use_gpu
        self._loaded = True

    def predict(self, image_path: str, **kwargs: Any) -> OCRResult:
        if not self._loaded:
            self.load()
        try:
            from modules.m6_ocr import detect_text  # type: ignore
        except ImportError as e:
            raise NotInstalledError(f"Failed to import mockup m6_ocr: {e}") from e

        t0 = time.perf_counter()
        texts, ocr_info = detect_text(image_path=image_path, use_gpu=self.use_gpu)
        elapsed = time.perf_counter() - t0

        normalized = []
        for t in texts:
            bb = t.get("bbox", {})
            x1 = float(bb.get("x", 0))
            y1 = float(bb.get("y", 0))
            x2 = x1 + float(bb.get("width", 0))
            y2 = y1 + float(bb.get("height", 0))
            normalized.append({
                "text": t.get("content", ""),
                "bbox_xyxy": [x1, y1, x2, y2],
                "confidence": float(t.get("confidence", 0.0)),
                "tag_type": t.get("tag_type"),
            })

        return OCRResult(
            texts=normalized,
            meta=RunMeta(
                model_name=self.name,
                params={"languages": self.languages, "use_gpu": self.use_gpu, "ocr_info": ocr_info},
                inference_time_s=elapsed,
                device="cuda" if self.use_gpu else "cpu",
            ),
        )


class _StubOCR(BaseOCR):
    install_hint: str = ""

    def is_available(self) -> bool:
        return False

    def load(self, languages: list[str] | None = None, **kwargs: Any) -> None:
        raise NotInstalledError(self.install_hint)

    def predict(self, image_path: str, **kwargs: Any) -> OCRResult:
        raise NotInstalledError(self.install_hint)


class PaddleOCREngine(_StubOCR):
    name = "paddleocr"
    install_hint = (
        "paddleocr not installed. Install with: "
        "pip install paddleocr paddlepaddle"
    )


class TesseractEngine(_StubOCR):
    name = "tesseract"
    install_hint = (
        "pytesseract not installed. Install with: "
        "pip install pytesseract  (also requires Tesseract binary on PATH)"
    )


OCR_REGISTRY: dict[str, type[BaseOCR]] = {
    "easyocr": EasyOCREngine,
    "paddleocr": PaddleOCREngine,
    "tesseract": TesseractEngine,
}


def get_ocr_engine(name: str) -> BaseOCR:
    if name not in OCR_REGISTRY:
        raise KeyError(
            f"Unknown OCR engine: {name}. Available: {sorted(OCR_REGISTRY.keys())}"
        )
    return OCR_REGISTRY[name]()


def list_ocr_engines() -> list[dict]:
    out = []
    for name, cls in OCR_REGISTRY.items():
        try:
            inst = cls()
            available = inst.is_available()
        except Exception:
            available = False
        out.append({
            "name": name,
            "available": available,
            "hint": getattr(cls, "install_hint", None) if not available else None,
        })
    return out
