# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Sequence

import numpy as np

from pid_pipeline.m4_symbol.label import Label


def filter_too_large(
    labels: list[Label],
    max_area_ratio: float = 0.10,
) -> list[Label]:
    """Drop bboxes whose normalized area exceeds max_area_ratio."""
    if max_area_ratio <= 0:
        return list(labels)

    kept = []
    for lbl in labels:
        area = (lbl.bottomX - lbl.topX) * (lbl.bottomY - lbl.topY)
        if area > max_area_ratio:
            continue
        kept.append(lbl)
    return kept


def filter_too_small(
    labels: list[Label],
    min_area_norm: float = 1e-6,
) -> list[Label]:
    """Drop bboxes below a minimum normalized area."""
    # min_area_norm <= 0 would mean keep everything including area 0
    # but the prompt says drop if area < min_area_norm.
    kept = []
    for lbl in labels:
        area = (lbl.bottomX - lbl.topX) * (lbl.bottomY - lbl.topY)
        if area < min_area_norm:
            continue
        kept.append(lbl)
    return kept


def filter_extreme_aspect(
    labels: list[Label],
    max_aspect: float = 8.0,
) -> list[Label]:
    """Drop bboxes with max(w,h)/min(w,h) > max_aspect. Handles degenerate boxes."""
    if max_aspect <= 0:
        return list(labels)

    kept = []
    for lbl in labels:
        w = lbl.bottomX - lbl.topX
        h = lbl.bottomY - lbl.topY

        if w <= 0 or h <= 0:
            # Degenerate box
            continue

        aspect = max(w, h) / min(w, h)
        if aspect > max_aspect:
            continue
        kept.append(lbl)
    return kept


def filter_border_zone(
    labels: list[Label],
    top: float = 0.05,
    bottom: float = 0.05,
    left: float = 0.03,
    right: float = 0.03,
) -> list[Label]:
    """Drop bboxes whose CENTER falls within the border strips."""
    kept = []
    for lbl in labels:
        cx = (lbl.topX + lbl.bottomX) / 2
        cy = (lbl.topY + lbl.bottomY) / 2

        drop = False
        if left > 0 and cx < left:
            drop = True
        elif right > 0 and cx > (1.0 - right):
            drop = True
        elif top > 0 and cy < top:
            drop = True
        elif bottom > 0 and cy > (1.0 - bottom):
            drop = True

        if not drop:
            kept.append(lbl)
    return kept


def apply_geometry_filters(
    labels: list[Label],
    *,
    max_area_ratio: float = 0.10,
    min_area_norm: float = 1e-6,
    max_aspect: float = 8.0,
    border_top: float = 0.05,
    border_bottom: float = 0.05,
    border_left: float = 0.03,
    border_right: float = 0.03,
) -> tuple[list[Label], dict[str, int]]:
    """Apply all four filters in order: too_large -> too_small -> extreme_aspect -> border_zone."""
    n_input = len(labels)

    # 1. too_large
    kept_large = filter_too_large(labels, max_area_ratio)
    n_too_large = n_input - len(kept_large)

    # 2. too_small
    kept_small = filter_too_small(kept_large, min_area_norm)
    n_too_small = len(kept_large) - len(kept_small)

    # 3. extreme_aspect
    kept_aspect = filter_extreme_aspect(kept_small, max_aspect)
    n_extreme_aspect = len(kept_small) - len(kept_aspect)

    # 4. border_zone
    kept_border = filter_border_zone(
        kept_aspect,
        top=border_top,
        bottom=border_bottom,
        left=border_left,
        right=border_right
    )
    n_border_zone = len(kept_aspect) - len(kept_border)

    counts = {
        "input": n_input,
        "too_large": n_too_large,
        "too_small": n_too_small,
        "extreme_aspect": n_extreme_aspect,
        "border_zone": n_border_zone,
        "kept": len(kept_border),
    }

    return kept_border, counts


# ---------------------------------------------------------------------------
# Pixel-space post filters (Track B image pipeline)
# ---------------------------------------------------------------------------
#
# The functions above operate on the normalized [0, 1] Label coordinates
# that the legacy DXF / Azure path uses. The image path produces raw
# pixel-space xyxy ndarrays from ultralytics, so we keep a parallel set
# of filters that work directly on those inputs to avoid round-tripping
# through the Label dataclass.
#
# These are intentionally heuristic (no learned model) — their job is
# simply to suppress the "obvious junk" that survives YOLO's confidence
# threshold: full-page frames / title blocks, the legend table at the
# bottom-right of every SSAFY drawing, and over-low-confidence noise.


def is_frame_box(
    bbox: Sequence[float] | np.ndarray,
    image_size: tuple[int, int],
    *,
    area_thr: float = 0.30,
    edge_margin: float = 0.05,
) -> bool:
    """True iff a bbox covers the drawing frame / title block.

    Heuristic: ANY box whose absolute area exceeds ``area_thr`` of the
    canvas, AND whose corners sit within ``edge_margin`` of the page
    edges, is flagged as a frame element. This catches both the outer
    rectangle and the title block (which routinely tries to register
    as a giant valve in our v2 weights).
    """
    if bbox is None:
        return False
    x1, y1, x2, y2 = (float(v) for v in bbox)
    w_img, h_img = image_size
    if w_img <= 0 or h_img <= 0:
        return False
    area = max(0.0, (x2 - x1)) * max(0.0, (y2 - y1))
    canvas_area = float(w_img * h_img)
    if canvas_area <= 0:
        return False
    if area / canvas_area < area_thr:
        return False
    # All four corners must be near the canvas edges
    margin_x = edge_margin * w_img
    margin_y = edge_margin * h_img
    near_left = x1 <= margin_x
    near_right = (w_img - x2) <= margin_x
    near_top = y1 <= margin_y
    near_bottom = (h_img - y2) <= margin_y
    return near_left and near_right and near_top and near_bottom


def is_legend_grid(
    boxes_in_region: Iterable[Sequence[float] | np.ndarray],
    *,
    min_count: int = 4,
    align_tol: float = 0.10,
) -> bool:
    """True iff a cluster of same-class boxes forms a legend-style grid.

    The SSAFY symbol legend renders one of every block in a regular grid;
    YOLO loves to detect each cell with the right class label. We flag
    such a cluster by checking that ≥``min_count`` boxes share a row or
    column (centroids align within ``align_tol`` of the median symbol
    width / height).
    """
    boxes_arr = np.asarray(list(boxes_in_region), dtype=np.float32)
    if len(boxes_arr) < min_count:
        return False

    cxs = (boxes_arr[:, 0] + boxes_arr[:, 2]) / 2.0
    cys = (boxes_arr[:, 1] + boxes_arr[:, 3]) / 2.0
    ws = boxes_arr[:, 2] - boxes_arr[:, 0]
    hs = boxes_arr[:, 3] - boxes_arr[:, 1]
    if not len(ws) or not len(hs):
        return False
    median_w = float(np.median(ws))
    median_h = float(np.median(hs))
    if median_w <= 0 or median_h <= 0:
        return False
    row_tol = align_tol * median_h
    col_tol = align_tol * median_w

    def _aligned_count(values: np.ndarray, tol: float) -> int:
        # Greedy bucket: for each value, count peers within tol.
        best = 0
        for v in values:
            best = max(best, int(np.sum(np.abs(values - v) <= tol)))
        return best

    return (
        _aligned_count(cys, row_tol) >= min_count
        or _aligned_count(cxs, col_tol) >= min_count
    )


def _iou_xyxy(a: np.ndarray, b: np.ndarray) -> float:
    inter_x1 = max(a[0], b[0])
    inter_y1 = max(a[1], b[1])
    inter_x2 = min(a[2], b[2])
    inter_y2 = min(a[3], b[3])
    iw = max(0.0, inter_x2 - inter_x1)
    ih = max(0.0, inter_y2 - inter_y1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    if union <= 0:
        return 0.0
    return float(inter / union)


def _greedy_nms(
    boxes: np.ndarray, scores: np.ndarray, iou_thr: float = 0.55,
) -> np.ndarray:
    """Score-ordered greedy NMS, returns kept indices."""
    if len(boxes) == 0:
        return np.array([], dtype=int)
    order = np.argsort(-scores)
    kept: list[int] = []
    used = np.zeros(len(boxes), dtype=bool)
    for idx in order:
        if used[idx]:
            continue
        kept.append(int(idx))
        for j in order:
            if used[j] or j == idx:
                continue
            if _iou_xyxy(boxes[idx], boxes[j]) >= iou_thr:
                used[j] = True
    return np.array(kept, dtype=int)


def apply_post_filters(
    boxes: np.ndarray,
    scores: np.ndarray,
    classes: np.ndarray,
    *,
    image_size: tuple[int, int],
    conf_min: float = 0.35,
    frame_area_thr: float = 0.30,
    frame_edge_margin: float = 0.05,
    legend_min_count: int = 4,
    extra_nms_iou: float = 0.55,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pixel-space post-filters for Track B image pipeline output.

    Steps:
      1. Drop detections whose conf < ``conf_min``
      2. Drop frame boxes (per :func:`is_frame_box`)
      3. Drop legend-grid clusters (per :func:`is_legend_grid`, per class)
      4. Re-run a class-agnostic greedy NMS at ``extra_nms_iou`` to
         clean up any duplicate boxes that survived per-class NMS.

    Inputs and outputs are parallel ndarrays (xyxy boxes, scores,
    integer class ids).
    """
    boxes = np.asarray(boxes, dtype=np.float32).reshape(-1, 4)
    scores = np.asarray(scores, dtype=np.float32).reshape(-1)
    classes = np.asarray(classes, dtype=int).reshape(-1)
    if len(boxes) == 0:
        return boxes, scores, classes

    # 1. confidence cutoff
    keep = scores >= conf_min
    boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
    if len(boxes) == 0:
        return boxes, scores, classes

    # 2. frame boxes
    frame_mask = np.array(
        [is_frame_box(b, image_size,
                      area_thr=frame_area_thr,
                      edge_margin=frame_edge_margin)
         for b in boxes],
        dtype=bool,
    )
    keep = ~frame_mask
    boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
    if len(boxes) == 0:
        return boxes, scores, classes

    # 3. legend grid: per class, drop the whole cluster if it forms one
    drop_mask = np.zeros(len(boxes), dtype=bool)
    by_cls: dict[int, list[int]] = defaultdict(list)
    for i, c in enumerate(classes):
        by_cls[int(c)].append(i)
    for c, idxs in by_cls.items():
        if len(idxs) < legend_min_count:
            continue
        sub = boxes[idxs]
        if is_legend_grid(sub, min_count=legend_min_count):
            for i in idxs:
                drop_mask[i] = True
    keep = ~drop_mask
    boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
    if len(boxes) == 0:
        return boxes, scores, classes

    # 4. extra class-agnostic NMS to clean up duplicates that survived
    #    per-class NMS (e.g. two near-identical boxes with different
    #    class predictions on the same symbol).
    kept_idx = _greedy_nms(boxes, scores, iou_thr=extra_nms_iou)
    return boxes[kept_idx], scores[kept_idx], classes[kept_idx]
