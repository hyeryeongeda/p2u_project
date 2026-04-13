"""Model registry — uniform wrappers for detection / line / OCR / topology / VLM."""
from __future__ import annotations

from registry.base import (
    BaseDetector,
    BaseLineDetector,
    BaseOCR,
    BaseTopology,
    BaseVLM,
    DetectionResult,
    LineResult,
    NotInstalledError,
    OCRResult,
    RunMeta,
    TopologyResult,
    VLMResult,
)


def get_detector(name: str) -> BaseDetector:
    from registry.m4_detectors import get_detector as _g
    return _g(name)


def list_detectors() -> list[dict]:
    from registry.m4_detectors import list_detectors as _l
    return _l()


def get_line_detector(name: str) -> BaseLineDetector:
    from registry.m5_pipe_detectors import get_line_detector as _g
    return _g(name)


def list_line_detectors() -> list[dict]:
    from registry.m5_pipe_detectors import list_line_detectors as _l
    return _l()


def get_ocr_engine(name: str) -> BaseOCR:
    from registry.m6_ocr_engines import get_ocr_engine as _g
    return _g(name)


def list_ocr_engines() -> list[dict]:
    from registry.m6_ocr_engines import list_ocr_engines as _l
    return _l()


def get_topology_engine(name: str) -> BaseTopology:
    from registry.m7_topology import get_topology_engine as _g
    return _g(name)


def list_topology_engines() -> list[dict]:
    from registry.m7_topology import list_topology_engines as _l
    return _l()


def get_vlm(name: str) -> BaseVLM:
    from registry.m10_vlm import get_vlm as _g
    return _g(name)


def list_vlms() -> list[dict]:
    from registry.m10_vlm import list_vlms as _l
    return _l()


def list_all() -> dict:
    """Return availability snapshot for every registered model across module types."""
    out: dict = {}
    for label, fn in [
        ("m4_detection", list_detectors),
        ("m5_line", list_line_detectors),
        ("m6_ocr", list_ocr_engines),
        ("m7_topology", list_topology_engines),
        ("m10_vlm", list_vlms),
    ]:
        try:
            out[label] = fn()
        except Exception as e:
            out[label] = [{"error": str(e)}]
    return out


__all__ = [
    "BaseDetector",
    "BaseLineDetector",
    "BaseOCR",
    "BaseTopology",
    "BaseVLM",
    "DetectionResult",
    "LineResult",
    "OCRResult",
    "TopologyResult",
    "VLMResult",
    "RunMeta",
    "NotInstalledError",
    "get_detector",
    "list_detectors",
    "get_line_detector",
    "list_line_detectors",
    "get_ocr_engine",
    "list_ocr_engines",
    "get_topology_engine",
    "list_topology_engines",
    "get_vlm",
    "list_vlms",
    "list_all",
]
