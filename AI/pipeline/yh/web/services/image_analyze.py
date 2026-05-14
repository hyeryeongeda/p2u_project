# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Image-path symbol analysis service for the Track B UI demo.

Given a P&ID page image (PNG/JPG), run the v2 YOLO weights on it via a
SAHI-style tile + per-class NMS merge, then emit a stable JSON shape
the React canvas can render directly:

    {
      "drawing_id": <filename>,
      "canvas": {"width", "height"},
      "nodes": [{"id", "model", "tag", "location", "bbox",
                 "conf", "ui_icon"}, ...],
      "edges": [],   # M5/M7 wiring intentionally deferred for Track B
      "meta": {"weights", "inference_ms", "n_raw", "n_after_nms"}
    }

The module is intentionally graph-free — Track B wires symbols only.
Edges remain an empty list, which keeps the contract stable for when
M5/M7 line/topology is folded back in.

Singleton model loading:
    The ultralytics YOLO model is loaded the first time
    :func:`analyze_image_to_structure` runs (so importing this module
    or starting the FastAPI app stays cheap).
"""

from __future__ import annotations

import time
from pathlib import Path
from threading import Lock
from typing import Optional

import cv2
import numpy as np
import yaml

# Lazy-import ultralytics so that `import web.services.image_analyze` doesn't
# trigger the full torch/ultralytics import chain. The actual call site
# (model load) is inside _get_model().

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

DEFAULT_WEIGHTS = (
    REPO_ROOT
    / "training"
    / "runs"
    / "m4_symbol_yolov8l_ssafy_v2"
    / "weights"
    / "best.pt"
)
DEFAULT_TILES_ROOT = REPO_ROOT / "data" / "interim" / "ssafy_tiles"
ICON_MAPPING_PATH = REPO_ROOT / "data" / "raw" / "ssafy" / "icon_mapping.yaml"

MODEL_TAG = "m4_symbol_yolov8l_ssafy_v2"

_model_lock = Lock()
_model_cache: dict[str, object] = {}
_class_names_cache: list[str] | None = None
_icon_mapping_cache: dict[str, str] | None = None


def _get_model(weights: Path | None = None):
    """Lazy singleton — load the ultralytics YOLO model once."""
    global _model_cache
    weights = weights or DEFAULT_WEIGHTS
    key = str(weights)
    with _model_lock:
        if key in _model_cache:
            return _model_cache[key]
        if not weights.exists():
            raise FileNotFoundError(f"weights not found: {weights}")
        # Local import to avoid heavy startup cost
        from ultralytics import YOLO
        model = YOLO(str(weights))
        _model_cache[key] = model
        return model


def _get_class_names(tiles_root: Path | None = None) -> list[str]:
    """Read class names from the dataset's data.yaml. Cached."""
    global _class_names_cache
    if _class_names_cache is not None:
        return _class_names_cache
    tiles_root = tiles_root or DEFAULT_TILES_ROOT
    data_yaml = tiles_root / "data.yaml"
    with data_yaml.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    names = data["names"]
    if isinstance(names, list):
        out = list(names)
    else:
        out = [names[i] for i in range(len(names))]
    _class_names_cache = out
    return out


def _get_icon_mapping() -> dict[str, str]:
    """Read SSAFY class → UI_ICON filename mapping. Cached."""
    global _icon_mapping_cache
    if _icon_mapping_cache is not None:
        return _icon_mapping_cache
    if not ICON_MAPPING_PATH.exists():
        _icon_mapping_cache = {}
        return _icon_mapping_cache
    data = yaml.safe_load(ICON_MAPPING_PATH.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        data = {}
    _icon_mapping_cache = {str(k): str(v) for k, v in data.items()}
    return _icon_mapping_cache


def _tile_coords(width: int, height: int, size: int, overlap: int):
    """Generate left/top tile origins covering the whole image.

    Lifted from scripts/infer_m4_yolo.py to keep the SAHI-style merge
    path identical to the offline B-1 verification.
    """
    stride = max(1, size - overlap)
    xs = list(range(0, max(1, width - size + 1), stride))
    if not xs or xs[-1] + size < width:
        xs.append(max(0, width - size))
    ys = list(range(0, max(1, height - size + 1), stride))
    if not ys or ys[-1] + size < height:
        ys.append(max(0, height - size))
    return xs, ys


def _per_class_nms(
    boxes: np.ndarray,
    scores: np.ndarray,
    classes: np.ndarray,
    iou_thr: float = 0.45,
):
    """Per-class NMS on (xyxy, score, class) arrays."""
    if len(boxes) == 0:
        return boxes, scores, classes
    keep_masks: list[np.ndarray] = []
    for c in np.unique(classes):
        mask = classes == c
        b = boxes[mask].astype(np.float32)
        s = scores[mask].astype(np.float32)
        if len(b) == 0:
            continue
        b_xywh = np.column_stack(
            [b[:, 0], b[:, 1], b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]]
        )
        idx = cv2.dnn.NMSBoxes(
            b_xywh.tolist(), s.tolist(), 0.05, iou_thr,
        )
        if len(idx) == 0:
            continue
        idx = np.array(idx).flatten()
        keep_mask = np.zeros(len(boxes), dtype=bool)
        orig_idx = np.where(mask)[0]
        keep_mask[orig_idx[idx]] = True
        keep_masks.append(keep_mask)
    if not keep_masks:
        return boxes[:0], scores[:0], classes[:0]
    keep = np.logical_or.reduce(keep_masks)
    return boxes[keep], scores[keep], classes[keep]


def _read_image(path: Path) -> np.ndarray:
    """Decode an image file into a BGR ndarray (the format YOLO expects)."""
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        # Fallback for filename quirks: read raw bytes -> imdecode
        data = np.fromfile(str(path), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"cannot decode image: {path}")
    return img


def analyze_image_to_structure(
    path: Path,
    *,
    conf: float = 0.25,
    tile: int = 640,
    overlap: int = 128,
    iou_thr: float = 0.45,
    weights: Optional[Path] = None,
    apply_post_filters: bool = True,
    post_filter_conf_min: float = 0.35,
) -> dict:
    """Run v2 YOLO + SAHI tile/NMS on an image, emit canvas-ready JSON.

    Parameters
    ----------
    path
        Path to a PNG / JPG file. The caller is responsible for any
        PDF→PNG conversion.
    conf, tile, overlap, iou_thr
        Inference / merge knobs (defaults match B-1 offline runs).
    weights
        Override model weights (defaults to v2 best.pt).
    apply_post_filters
        Run :func:`pid_pipeline.m4b_filter.geometry_filters.apply_post_filters`
        on the merged detections to drop frame boxes / legend grids /
        sub-conf detections.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"image not found: {path}")

    t0 = time.perf_counter()
    img = _read_image(path)
    h, w = img.shape[:2]

    model = _get_model(weights)
    class_names = _get_class_names()
    icon_mapping = _get_icon_mapping()

    xs, ys = _tile_coords(w, h, tile, overlap)
    all_boxes: list[np.ndarray] = []
    all_scores: list[np.ndarray] = []
    all_classes: list[np.ndarray] = []

    for ty in ys:
        for tx in xs:
            ty_c = max(0, min(ty, h - tile))
            tx_c = max(0, min(tx, w - tile))
            tile_img = img[ty_c:ty_c + tile, tx_c:tx_c + tile]
            res = model.predict(source=tile_img, conf=conf, verbose=False)[0]
            if res.boxes is None or len(res.boxes) == 0:
                continue
            b = res.boxes.xyxy.cpu().numpy()
            s = res.boxes.conf.cpu().numpy()
            c = res.boxes.cls.cpu().numpy().astype(int)
            b_shift = b.copy()
            b_shift[:, [0, 2]] += tx_c
            b_shift[:, [1, 3]] += ty_c
            all_boxes.append(b_shift)
            all_scores.append(s)
            all_classes.append(c)

    if all_boxes:
        boxes = np.concatenate(all_boxes, axis=0)
        scores = np.concatenate(all_scores, axis=0)
        classes = np.concatenate(all_classes, axis=0)
    else:
        boxes = np.empty((0, 4), dtype=np.float32)
        scores = np.empty((0,), dtype=np.float32)
        classes = np.empty((0,), dtype=int)

    n_raw = int(len(boxes))
    boxes, scores, classes = _per_class_nms(boxes, scores, classes, iou_thr=iou_thr)
    n_after_nms = int(len(boxes))

    if apply_post_filters and n_after_nms > 0:
        # Local import to avoid a circular pull when the filter module
        # imports core types at module load.
        from pid_pipeline.m4b_filter.geometry_filters import (
            apply_post_filters as _apply_post,
        )
        boxes, scores, classes = _apply_post(
            boxes, scores, classes,
            image_size=(w, h),
            conf_min=post_filter_conf_min,
        )

    nodes: list[dict] = []
    for i, (bb, sc, cl) in enumerate(zip(boxes, scores, classes), start=1):
        x1, y1, x2, y2 = (float(v) for v in bb)
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        cls_idx = int(cl)
        model_name = class_names[cls_idx] if 0 <= cls_idx < len(class_names) else str(cls_idx)
        ui_icon = icon_mapping.get(model_name) or None
        nodes.append({
            "id": f"n{i}",
            "model": model_name,
            "tag": "",
            "location": [round(cx, 1), round(cy, 1)],
            "bbox": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
            "conf": round(float(sc), 3),
            "ui_icon": ui_icon,
        })

    inference_ms = int(round((time.perf_counter() - t0) * 1000))

    return {
        "drawing_id": path.name,
        "canvas": {"width": int(w), "height": int(h)},
        "nodes": nodes,
        "edges": [],
        "meta": {
            "weights": MODEL_TAG,
            "inference_ms": inference_ms,
            "n_raw": n_raw,
            "n_after_nms": n_after_nms,
        },
    }
