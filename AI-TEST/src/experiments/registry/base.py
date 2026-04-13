"""Abstract interfaces and result dataclasses for every module type."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar


class NotInstalledError(RuntimeError):
    """Raised by stub wrappers when an optional dependency is missing.

    SingleRun catches this and records the run with status='skipped'.
    The grid search continues with the next combination.
    """


@dataclass
class RunMeta:
    model_name: str
    params: dict
    inference_time_s: float = 0.0
    device: str = "cpu"
    error: str | None = None


@dataclass
class DetectionResult:
    """Output of a symbol detector. boxes use xyxy in image pixel coordinates."""
    boxes: list[dict] = field(default_factory=list)
    # Each box: {"class_id": int, "class_name": str,
    #            "bbox_xyxy": [x1, y1, x2, y2], "confidence": float}
    image_size: tuple[int, int] = (0, 0)  # (width, height)
    meta: RunMeta = field(default_factory=lambda: RunMeta(model_name="", params={}))


@dataclass
class LineResult:
    """Output of a line/pipe detector."""
    lines: list[dict] = field(default_factory=list)
    # Each line: {"start": [x, y], "end": [x, y], "length": float, "angle": float}
    meta: RunMeta = field(default_factory=lambda: RunMeta(model_name="", params={}))


@dataclass
class OCRResult:
    """Output of an OCR engine."""
    texts: list[dict] = field(default_factory=list)
    # Each text: {"text": str, "bbox_xyxy": [x1,y1,x2,y2],
    #             "confidence": float, "tag_type": str | None}
    meta: RunMeta = field(default_factory=lambda: RunMeta(model_name="", params={}))


@dataclass
class TopologyResult:
    """Output of a topology builder."""
    num_nodes: int = 0
    num_edges: int = 0
    connections: list[dict] = field(default_factory=list)
    # Each connection: {"from": str, "to": str, "via": str}
    isolated_nodes: list[str] = field(default_factory=list)
    meta: RunMeta = field(default_factory=lambda: RunMeta(model_name="", params={}))


@dataclass
class VLMResult:
    """Output of a VLM classifier on a single crop."""
    classification: str = ""
    confidence: float = 0.0
    logits: dict | None = None
    meta: RunMeta = field(default_factory=lambda: RunMeta(model_name="", params={}))


# ---------------------------------------------------------------------------
# Abstract base classes
# ---------------------------------------------------------------------------


class BaseDetector(ABC):
    name: ClassVar[str] = "base_detector"

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def load(self, weights: str | None = None, device: str = "cuda", **kwargs: Any) -> None:
        ...

    @abstractmethod
    def predict(
        self,
        image_path: str,
        conf_threshold: float = 0.25,
        **kwargs: Any,
    ) -> DetectionResult:
        ...


class BaseLineDetector(ABC):
    name: ClassVar[str] = "base_line_detector"

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def load(self, **kwargs: Any) -> None:
        ...

    @abstractmethod
    def predict(
        self,
        image_path: str,
        symbols: list[dict] | None = None,
        **kwargs: Any,
    ) -> LineResult:
        ...


class BaseOCR(ABC):
    name: ClassVar[str] = "base_ocr"

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def load(self, languages: list[str] | None = None, **kwargs: Any) -> None:
        ...

    @abstractmethod
    def predict(self, image_path: str, **kwargs: Any) -> OCRResult:
        ...


class BaseTopology(ABC):
    name: ClassVar[str] = "base_topology"

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def build(
        self,
        symbols: list[dict],
        pipes: list[dict],
        texts: list[dict],
        **kwargs: Any,
    ) -> TopologyResult:
        ...


class BaseVLM(ABC):
    name: ClassVar[str] = "base_vlm"

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def load(self, model_path: str, device: str = "cuda", **kwargs: Any) -> None:
        ...

    @abstractmethod
    def classify(self, crop_image: Any, prompt: str, **kwargs: Any) -> VLMResult:
        ...
