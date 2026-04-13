"""M5 pipe/line detection wrappers — Hough (mockup) and stubs."""
from __future__ import annotations

import time
from typing import Any

import experiments._bootstrap  # noqa: F401

from registry.base import (
    BaseLineDetector,
    LineResult,
    NotInstalledError,
    RunMeta,
)


class HoughLineDetector(BaseLineDetector):
    """Wraps mockup.modules.m5_line_detect.detect_lines."""

    name = "hough"

    def __init__(self) -> None:
        self._loaded = False

    def load(self, **kwargs: Any) -> None:
        # Stateless — verify cv2 is importable
        try:
            import cv2  # noqa: F401
        except ImportError as e:
            raise NotInstalledError(
                "opencv-python not installed. Install with: pip install opencv-python"
            ) from e
        self._loaded = True

    def predict(
        self,
        image_path: str,
        symbols: list[dict] | None = None,
        canny_low: int = 50,
        canny_high: int = 150,
        hough_threshold: int = 80,
        min_line_length: int = 50,
        max_line_gap: int = 10,
        **kwargs: Any,
    ) -> LineResult:
        if not self._loaded:
            self.load()
        try:
            from modules.m5_line_detect import detect_lines  # type: ignore
        except ImportError as e:
            raise NotInstalledError(f"Failed to import mockup m5_line_detect: {e}") from e

        t0 = time.perf_counter()
        pipes, stats = detect_lines(
            image_path=image_path,
            symbols=symbols or [],
            canny_low=canny_low,
            canny_high=canny_high,
            hough_threshold=hough_threshold,
            min_line_length=min_line_length,
            max_line_gap=max_line_gap,
        )
        elapsed = time.perf_counter() - t0

        lines = []
        for p in pipes:
            start = p.get("start", {})
            end = p.get("end", {})
            lines.append({
                "start": [int(start.get("x", 0)), int(start.get("y", 0))],
                "end": [int(end.get("x", 0)), int(end.get("y", 0))],
                "length": float(p.get("length", 0)),
                "angle": float(p.get("angle", 0)),
                "type": p.get("type", "solid"),
            })

        return LineResult(
            lines=lines,
            meta=RunMeta(
                model_name=self.name,
                params={
                    "canny_low": canny_low,
                    "canny_high": canny_high,
                    "hough_threshold": hough_threshold,
                    "min_line_length": min_line_length,
                    "max_line_gap": max_line_gap,
                    "stats": stats,
                },
                inference_time_s=elapsed,
                device="cpu",
            ),
        )


class _StubLineDetector(BaseLineDetector):
    install_hint: str = ""

    def is_available(self) -> bool:
        return False

    def load(self, **kwargs: Any) -> None:
        raise NotInstalledError(self.install_hint)

    def predict(self, image_path: str, symbols: list[dict] | None = None, **kwargs: Any) -> LineResult:
        raise NotInstalledError(self.install_hint)


class DeepHoughLineDetector(_StubLineDetector):
    name = "deep_hough"
    install_hint = "Deep Hough line detector not implemented yet."


class SkeletonLineDetector(_StubLineDetector):
    name = "skeleton"
    install_hint = "Skeleton-based line detector not implemented yet."


LINE_REGISTRY: dict[str, type[BaseLineDetector]] = {
    "hough": HoughLineDetector,
    "deep_hough": DeepHoughLineDetector,
    "skeleton": SkeletonLineDetector,
}


def get_line_detector(name: str) -> BaseLineDetector:
    if name not in LINE_REGISTRY:
        raise KeyError(
            f"Unknown line detector: {name}. Available: {sorted(LINE_REGISTRY.keys())}"
        )
    return LINE_REGISTRY[name]()


def list_line_detectors() -> list[dict]:
    out = []
    for name, cls in LINE_REGISTRY.items():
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
