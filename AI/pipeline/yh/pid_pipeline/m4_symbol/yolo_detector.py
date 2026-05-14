# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""YOLO-based symbol detector adapter for the M4 stage.

This module wraps a trained ultralytics YOLO model (.pt) so that
downstream pid-pipeline code can consume Pydantic `Label` objects
without importing ultralytics directly.

Two detection modes are provided:

    detect(image)
        Run inference on a single image tile (already sized for the
        model, typically 640x640). Useful when the caller has already
        tiled the drawing and just wants per-tile detections.

    detect_tiled(image)
        Accept a full-resolution drawing, tile it with overlap, run
        inference per tile, then merge detections via per-class NMS.
        Mirrors SAHI (Slicing-Aided Hyper Inference) behaviour.

The `ultralytics` package is lazy-imported inside `_ensure_model()`,
so pid-pipeline's m7_topology / m5_lines / etc. do NOT transitively
require torch at import time. Only callers that actually invoke
detection pull in the heavy dependency.

Weights and class names are supplied via `YoloDetectorConfig`:

    config = YoloDetectorConfig(
        weights_path=Path("training/runs/m4_symbol_yolov8n/weights/best.pt"),
        class_names=[...32 names...],
        conf_threshold=0.25,
        device="0",          # "cpu" or GPU index
    )
    detector = YoloDetector(config)
    labels: list[Label] = detector.detect_tiled(img_bgr)

Notes on changes from the Azure reference
-----------------------------------------
The Microsoft reference `symbol_detection_inference_service.py` calls out
to a hosted symbol-detection API. pid-pipeline keeps the inference local
via YOLO weights. The Label schema stays identical so M4b onwards are
unaffected.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from pid_pipeline.m4_symbol.label import Label


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

@dataclass
class YoloDetectorConfig:
    """All knobs for one detector instance.

    weights_path: the .pt file produced by ultralytics training.
    class_names : list of human-readable class names, indexed by the
                  class IDs that YOLO emits (0..nc-1).
    conf_threshold   : minimum detector confidence to keep a box.
    iou_nms_threshold: IoU threshold used when merging overlapping
                       detections from adjacent tiles.
    device           : GPU index string like "0" (default) or "cpu" for
                       CUDA-less environments. Project policy: all AI work
                       runs on GPU; "cpu" is a fallback for portability
                       (tests, CI) only.
    tile_size        : side of the square tiles used by detect_tiled.
                       Should match the imgsz the model was trained on.
    tile_overlap     : pixels of overlap between adjacent tiles.
    """
    weights_path: Path
    class_names: list[str] = field(default_factory=list)
    conf_threshold: float = 0.25
    iou_nms_threshold: float = 0.45
    device: str = "0"
    tile_size: int = 640
    tile_overlap: int = 128
    # Test-Time Augmentation (TTA). When True, ultralytics internally runs
    # the model on multiple scales/flips and ensembles the boxes. Adds
    # ~3x latency. P&ID flip TTA is questionable (text labels are
    # orientation-sensitive) — measure on val before adopting in production.
    # Plan rule: if Δ mAP < -0.02 vs baseline → revert to augment=False.
    augment: bool = False

    def __post_init__(self) -> None:
        if self.tile_overlap >= self.tile_size:
            raise ValueError("tile_overlap must be < tile_size")
        if not 0.0 < self.conf_threshold < 1.0:
            raise ValueError("conf_threshold must be in (0, 1)")
        if not 0.0 < self.iou_nms_threshold < 1.0:
            raise ValueError("iou_nms_threshold must be in (0, 1)")
        self.weights_path = Path(self.weights_path)


# ---------------------------------------------------------------------------
# Pure helpers (no torch / no ultralytics imports here)
# ---------------------------------------------------------------------------

def boxes_to_labels(
    boxes_xyxy: np.ndarray,
    class_ids: np.ndarray,
    scores: np.ndarray,
    class_names: list[str],
    id_offset: int = 0,
) -> list[Label]:
    """Convert a YOLO-style prediction batch into pid_pipeline Label objects.

    Shapes:
        boxes_xyxy: (N, 4) float — absolute pixel coords (x1, y1, x2, y2)
        class_ids : (N,)  int
        scores    : (N,)  float in [0, 1]
    """
    if len(boxes_xyxy) != len(class_ids) or len(boxes_xyxy) != len(scores):
        raise ValueError(
            "boxes_xyxy, class_ids, scores must have the same length"
        )
    labels: list[Label] = []
    for i in range(len(boxes_xyxy)):
        cid = int(class_ids[i])
        if cid < 0 or cid >= len(class_names):
            raise IndexError(
                f"class id {cid} is out of range for class_names (len={len(class_names)})"
            )
        box = boxes_xyxy[i]
        labels.append(Label(
            id=id_offset + i,
            label=class_names[cid],
            score=float(scores[i]),
            topX=float(box[0]),
            topY=float(box[1]),
            bottomX=float(box[2]),
            bottomY=float(box[3]),
        ))
    return labels


def tile_origins(width: int, height: int, tile_size: int, overlap: int
                 ) -> tuple[list[int], list[int]]:
    """Compute tile top-left X/Y origins that fully cover the image.

    The last row/column is snapped to the image edge so nothing is missed.
    """
    if tile_size <= 0 or overlap < 0 or overlap >= tile_size:
        raise ValueError("invalid tile_size / overlap")
    stride = tile_size - overlap
    xs = list(range(0, max(1, width - tile_size + 1), stride))
    if not xs or xs[-1] + tile_size < width:
        xs.append(max(0, width - tile_size))
    ys = list(range(0, max(1, height - tile_size + 1), stride))
    if not ys or ys[-1] + tile_size < height:
        ys.append(max(0, height - tile_size))
    return xs, ys


def per_class_nms(
    boxes: np.ndarray,
    scores: np.ndarray,
    classes: np.ndarray,
    iou_threshold: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Apply per-class Non-Maximum Suppression.

    Each class is NMSed independently so that, e.g., a pump and a valve
    that happen to overlap are never merged into a single detection.

    Returns (boxes, scores, classes) subset arrays, preserving the
    highest-confidence box within each class cluster.
    """
    if len(boxes) == 0:
        return boxes, scores, classes

    keep_indices: list[int] = []
    for cls in np.unique(classes):
        mask = classes == cls
        b = boxes[mask]
        s = scores[mask]
        orig_idx = np.where(mask)[0]

        # Sort by score descending
        order = np.argsort(-s)
        b_sorted = b[order]
        orig_idx_sorted = orig_idx[order]

        kept_local: list[int] = []
        while len(b_sorted) > 0:
            head = b_sorted[0]
            kept_local.append(int(orig_idx_sorted[0]))
            if len(b_sorted) == 1:
                break
            rest = b_sorted[1:]
            # IoU between head and rest
            ix1 = np.maximum(head[0], rest[:, 0])
            iy1 = np.maximum(head[1], rest[:, 1])
            ix2 = np.minimum(head[2], rest[:, 2])
            iy2 = np.minimum(head[3], rest[:, 3])
            iw = np.maximum(0.0, ix2 - ix1)
            ih = np.maximum(0.0, iy2 - iy1)
            inter = iw * ih
            area_head = max(0.0, head[2] - head[0]) * max(0.0, head[3] - head[1])
            area_rest = (np.maximum(0.0, rest[:, 2] - rest[:, 0])
                         * np.maximum(0.0, rest[:, 3] - rest[:, 1]))
            union = area_head + area_rest - inter + 1e-9
            iou = inter / union
            keep_mask = iou <= iou_threshold
            b_sorted = rest[keep_mask]
            orig_idx_sorted = orig_idx_sorted[1:][keep_mask]

        keep_indices.extend(kept_local)

    keep_indices.sort()
    keep_arr = np.array(keep_indices, dtype=int)
    return boxes[keep_arr], scores[keep_arr], classes[keep_arr]


# ---------------------------------------------------------------------------
# Detector (lazy-loads ultralytics / torch)
# ---------------------------------------------------------------------------

class YoloDetector:
    """Adapter that runs a trained YOLO .pt and returns pid_pipeline Labels.

    The ultralytics package is imported lazily, so simply constructing
    this object never touches torch / CUDA. The heavy import only
    happens on the first `detect` / `detect_tiled` call.
    """

    def __init__(self, config: YoloDetectorConfig) -> None:
        self.config = config
        self._model = None  # populated on first use

    # --- lazy model loader ------------------------------------------------

    def _ensure_model(self):
        if self._model is None:
            from ultralytics import YOLO  # deferred

            if not self.config.weights_path.exists():
                raise FileNotFoundError(
                    f"YOLO weights not found: {self.config.weights_path}"
                )
            self._model = YOLO(str(self.config.weights_path))
        return self._model

    def is_loaded(self) -> bool:
        return self._model is not None

    # --- single-tile inference -------------------------------------------

    def detect(self, image: np.ndarray, id_offset: int = 0) -> list[Label]:
        """Run the model on `image` as a single forward pass.

        `image` may be any shape the model accepts (YOLO auto-letterboxes
        to `imgsz`). For consistent throughput though, pass a
        `tile_size x tile_size` crop that was already the model's input.

        Returns pid-pipeline Label objects in image-local coordinates.
        """
        model = self._ensure_model()
        res = model.predict(
            source=image,
            conf=self.config.conf_threshold,
            iou=self.config.iou_nms_threshold,
            device=self.config.device,
            augment=self.config.augment,
            verbose=False,
        )[0]
        if res.boxes is None or len(res.boxes) == 0:
            return []
        boxes = res.boxes.xyxy.cpu().numpy()
        class_ids = res.boxes.cls.cpu().numpy().astype(int)
        scores = res.boxes.conf.cpu().numpy()
        return boxes_to_labels(
            boxes, class_ids, scores, self.config.class_names, id_offset,
        )

    # --- full-image SAHI-style inference ---------------------------------

    def detect_tiled(self, image: np.ndarray) -> list[Label]:
        """Run tiled inference on a large drawing and NMS-merge.

        Image coordinate system is preserved: every returned Label's
        topX/topY/bottomX/bottomY is in the original image's pixel space.
        """
        if image.ndim < 2:
            raise ValueError("image must be at least 2D")
        h = image.shape[0]
        w = image.shape[1]
        cfg = self.config

        # Small images that fit in a single pass — go the short path.
        if h <= cfg.tile_size and w <= cfg.tile_size:
            return self.detect(image)

        model = self._ensure_model()
        xs, ys = tile_origins(w, h, cfg.tile_size, cfg.tile_overlap)

        all_boxes: list[np.ndarray] = []
        all_scores: list[np.ndarray] = []
        all_classes: list[np.ndarray] = []

        for ty in ys:
            ty = max(0, min(ty, h - cfg.tile_size))
            for tx in xs:
                tx = max(0, min(tx, w - cfg.tile_size))
                tile = image[ty:ty + cfg.tile_size, tx:tx + cfg.tile_size]
                res = model.predict(
                    source=tile,
                    conf=cfg.conf_threshold,
                    iou=cfg.iou_nms_threshold,
                    device=cfg.device,
                    augment=cfg.augment,
                    verbose=False,
                )[0]
                if res.boxes is None or len(res.boxes) == 0:
                    continue
                b = res.boxes.xyxy.cpu().numpy().copy()
                s = res.boxes.conf.cpu().numpy()
                c = res.boxes.cls.cpu().numpy().astype(int)
                # Shift tile-local boxes into global image coords
                b[:, [0, 2]] += tx
                b[:, [1, 3]] += ty
                all_boxes.append(b)
                all_scores.append(s)
                all_classes.append(c)

        if not all_boxes:
            return []

        boxes = np.concatenate(all_boxes, axis=0)
        scores = np.concatenate(all_scores, axis=0)
        classes = np.concatenate(all_classes, axis=0)

        boxes, scores, classes = per_class_nms(
            boxes, scores, classes, cfg.iou_nms_threshold,
        )
        return boxes_to_labels(
            boxes, classes, scores, cfg.class_names, id_offset=0,
        )

    # --- multi-scale tiled inference (adaptive tile size) ----------------

    def detect_tiled_multiscale(
        self,
        image: np.ndarray,
        scales: list[tuple[int, int]] | None = None,
    ) -> list[Label]:
        """Tiled inference at multiple tile sizes, unioned with per-class NMS.

        Addresses the slide-4 "도면마다 사이즈가 다름" issue: a single tile
        size can't cover every drawing well. On SSAFY samples empirically:
        - 640×640 tile (20% overlap) is perfect for medium-scale dwg_2
          where symbol-to-tile ratio is ~4-6%
        - 256×256 tile (50% overlap) recovers small-symbol drawings like
          dwg_1 where a 640 tile drops symbol ratio below 2% (detector
          trained at 640 imgsz saw symbols at ~4% of the tile, so <2%
          falls outside the trained distribution)

        Running both and merging via NMS catches missed symbols from the
        coarse pass while keeping the coarse pass's strong context on
        larger equipment glyphs.

        :param scales: list of (tile_size, tile_overlap) pairs. Defaults to
            ``[(640, 128), (256, 128)]``. The first scale is the model's
            native training size.
        """
        if scales is None:
            scales = [(640, 128), (256, 128)]

        cfg = self.config
        orig_size, orig_ov = cfg.tile_size, cfg.tile_overlap
        all_labels: list[Label] = []
        try:
            for ts, ov in scales:
                cfg.tile_size = ts
                cfg.tile_overlap = ov
                all_labels.extend(self.detect_tiled(image))
        finally:
            cfg.tile_size, cfg.tile_overlap = orig_size, orig_ov

        if not all_labels:
            return []

        # Merge via per-class NMS on the unioned detections.
        boxes = np.array([
            [lbl.topX, lbl.topY, lbl.bottomX, lbl.bottomY] for lbl in all_labels
        ])
        scores = np.array([lbl.score or 0.0 for lbl in all_labels])
        # Re-map label strings to class ids (names known from config).
        name_to_id = {n: i for i, n in enumerate(cfg.class_names)}
        classes = np.array([name_to_id.get(lbl.label, -1) for lbl in all_labels])
        # Drop any class the detector doesn't know (shouldn't happen).
        valid = classes >= 0
        boxes, scores, classes = boxes[valid], scores[valid], classes[valid]
        if len(boxes) == 0:
            return []
        boxes, scores, classes = per_class_nms(
            boxes, scores, classes, cfg.iou_nms_threshold,
        )
        return boxes_to_labels(
            boxes, classes, scores, cfg.class_names, id_offset=0,
        )

    # --- factory helpers --------------------------------------------------

    @classmethod
    def from_data_yaml(
        cls,
        weights_path: Path,
        data_yaml: Path,
        *,
        conf_threshold: float = 0.25,
        iou_nms_threshold: float = 0.45,
        device: str = "0",
        tile_size: int = 640,
        tile_overlap: int = 128,
        augment: bool = False,
    ) -> "YoloDetector":
        """Construct a detector by reading class names from a YOLO data.yaml.

        This matches the config produced by scripts/integrate_digitize_pid.py.
        """
        import yaml  # local import — pyyaml is a small dep

        with Path(data_yaml).open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        names = data.get("names", {})
        if isinstance(names, list):
            class_names = list(names)
        else:
            # mapping of int->str (or str->str); index by int sorted
            class_names = [names[i] for i in sorted(names.keys(), key=int)]

        return cls(YoloDetectorConfig(
            weights_path=Path(weights_path),
            class_names=class_names,
            conf_threshold=conf_threshold,
            iou_nms_threshold=iou_nms_threshold,
            device=device,
            tile_size=tile_size,
            tile_overlap=tile_overlap,
            augment=augment,
        ))
