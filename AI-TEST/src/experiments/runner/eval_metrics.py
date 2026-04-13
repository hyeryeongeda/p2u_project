"""Pure-numpy evaluation metrics — IoU, AP, mAP, CER, edge-F1."""
from __future__ import annotations

import numpy as np


# ---------------------------------------------------------------------------
# Detection metrics
# ---------------------------------------------------------------------------


def iou_xyxy(box_a: np.ndarray, box_b: np.ndarray) -> np.ndarray:
    """IoU between two sets of boxes in xyxy format.

    box_a: (N, 4)
    box_b: (M, 4)
    returns: (N, M) IoU matrix
    """
    if box_a.size == 0 or box_b.size == 0:
        return np.zeros((box_a.shape[0], box_b.shape[0]), dtype=np.float64)
    a = np.asarray(box_a, dtype=np.float64)
    b = np.asarray(box_b, dtype=np.float64)

    a_x1, a_y1, a_x2, a_y2 = a[:, 0:1], a[:, 1:2], a[:, 2:3], a[:, 3:4]
    b_x1, b_y1, b_x2, b_y2 = b[:, 0], b[:, 1], b[:, 2], b[:, 3]

    inter_x1 = np.maximum(a_x1, b_x1)
    inter_y1 = np.maximum(a_y1, b_y1)
    inter_x2 = np.minimum(a_x2, b_x2)
    inter_y2 = np.minimum(a_y2, b_y2)

    inter_w = np.clip(inter_x2 - inter_x1, 0, None)
    inter_h = np.clip(inter_y2 - inter_y1, 0, None)
    inter = inter_w * inter_h

    area_a = (a_x2 - a_x1) * (a_y2 - a_y1)
    area_b = (b_x2 - b_x1) * (b_y2 - b_y1)
    union = area_a + area_b - inter
    return np.where(union > 0, inter / union, 0.0)


def average_precision(recalls: np.ndarray, precisions: np.ndarray) -> float:
    """11-point PASCAL VOC interpolated AP."""
    if len(recalls) == 0:
        return 0.0
    ap = 0.0
    for t in np.linspace(0.0, 1.0, 11):
        mask = recalls >= t
        p = precisions[mask].max() if mask.any() else 0.0
        ap += p / 11.0
    return float(ap)


def _per_image_ap_for_class(
    pred_image_idx: list[int],
    pred_boxes: np.ndarray,
    pred_scores: np.ndarray,
    gt_image_idx: list[int],
    gt_boxes: np.ndarray,
    iou_thresh: float,
) -> tuple[float, int]:
    """Compute AP for one class across all images. Returns (AP, num_gt)."""
    num_gt = len(gt_boxes)
    if num_gt == 0:
        return 0.0, 0
    if len(pred_boxes) == 0:
        return 0.0, num_gt

    order = np.argsort(-pred_scores)
    pred_boxes = pred_boxes[order]
    pred_scores = pred_scores[order]
    pred_image_idx_arr = np.asarray(pred_image_idx)[order]

    gt_image_idx_arr = np.asarray(gt_image_idx)
    gt_used = np.zeros(num_gt, dtype=bool)

    tp = np.zeros(len(pred_boxes), dtype=np.float64)
    fp = np.zeros(len(pred_boxes), dtype=np.float64)

    for i in range(len(pred_boxes)):
        img_id = pred_image_idx_arr[i]
        gt_mask = gt_image_idx_arr == img_id
        if not gt_mask.any():
            fp[i] = 1.0
            continue
        gt_idx_local = np.where(gt_mask)[0]
        ious = iou_xyxy(pred_boxes[i:i + 1], gt_boxes[gt_idx_local])[0]
        best_local = int(np.argmax(ious))
        best_iou = float(ious[best_local])
        best_global = int(gt_idx_local[best_local])
        if best_iou >= iou_thresh and not gt_used[best_global]:
            tp[i] = 1.0
            gt_used[best_global] = True
        else:
            fp[i] = 1.0

    cum_tp = np.cumsum(tp)
    cum_fp = np.cumsum(fp)
    recalls = cum_tp / max(num_gt, 1)
    precisions = cum_tp / np.maximum(cum_tp + cum_fp, 1e-9)
    return average_precision(recalls, precisions), num_gt


def compute_ap_per_class(
    predictions: list[dict],
    ground_truths: list[dict],
    iou_thresh: float = 0.5,
    num_classes: int | None = None,
) -> dict[int, float]:
    """Compute per-class AP.

    predictions: list of {"image_id": int, "class_id": int, "bbox_xyxy": [..], "confidence": float}
    ground_truths: list of {"image_id": int, "class_id": int, "bbox_xyxy": [..]}
    """
    classes: set[int] = set()
    for p in predictions:
        classes.add(int(p["class_id"]))
    for g in ground_truths:
        classes.add(int(g["class_id"]))
    if num_classes is not None:
        classes.update(range(num_classes))

    out: dict[int, float] = {}
    for cls in sorted(classes):
        pred_subset = [p for p in predictions if int(p["class_id"]) == cls]
        gt_subset = [g for g in ground_truths if int(g["class_id"]) == cls]
        if not gt_subset:
            out[cls] = 0.0
            continue
        ap, _ = _per_image_ap_for_class(
            pred_image_idx=[int(p["image_id"]) for p in pred_subset],
            pred_boxes=np.asarray([p["bbox_xyxy"] for p in pred_subset], dtype=np.float64).reshape(-1, 4),
            pred_scores=np.asarray([float(p["confidence"]) for p in pred_subset], dtype=np.float64),
            gt_image_idx=[int(g["image_id"]) for g in gt_subset],
            gt_boxes=np.asarray([g["bbox_xyxy"] for g in gt_subset], dtype=np.float64).reshape(-1, 4),
            iou_thresh=iou_thresh,
        )
        out[cls] = ap
    return out


def compute_map(
    predictions: list[dict],
    ground_truths: list[dict],
    iou_thresh: float = 0.5,
    num_classes: int | None = None,
    class_agnostic: bool = False,
) -> dict:
    """Compute mAP and aggregate precision/recall.

    If class_agnostic=True, treat every box as class 0 (used for GroundingDINO
    where prompt-based labels don't map cleanly to GT class IDs).
    """
    if class_agnostic:
        preds = [{**p, "class_id": 0} for p in predictions]
        gts = [{**g, "class_id": 0} for g in ground_truths]
        per_class = compute_ap_per_class(preds, gts, iou_thresh=iou_thresh, num_classes=1)
    else:
        per_class = compute_ap_per_class(
            predictions, ground_truths, iou_thresh=iou_thresh, num_classes=num_classes
        )

    valid_aps = [ap for ap in per_class.values()]
    map_value = float(np.mean(valid_aps)) if valid_aps else 0.0

    total_tp, total_fp, total_fn = _global_pr(
        predictions, ground_truths, iou_thresh=iou_thresh, class_agnostic=class_agnostic
    )
    precision = total_tp / max(total_tp + total_fp, 1e-9)
    recall = total_tp / max(total_tp + total_fn, 1e-9)
    f1 = 2 * precision * recall / max(precision + recall, 1e-9)

    return {
        "mAP": map_value,
        "per_class_ap": {int(k): float(v) for k, v in per_class.items()},
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
    }


def _global_pr(
    predictions: list[dict],
    ground_truths: list[dict],
    iou_thresh: float,
    class_agnostic: bool,
) -> tuple[int, int, int]:
    """Greedy TP/FP/FN counting across the whole dataset."""
    by_image: dict[int, list[dict]] = {}
    for g in ground_truths:
        by_image.setdefault(int(g["image_id"]), []).append(g)

    tp = 0
    fp = 0
    matched_gts: set[tuple[int, int]] = set()  # (image_id, gt_index)

    sorted_preds = sorted(predictions, key=lambda p: -float(p["confidence"]))
    for p in sorted_preds:
        img_id = int(p["image_id"])
        gts_here = by_image.get(img_id, [])
        if not gts_here:
            fp += 1
            continue
        candidates = []
        for idx, g in enumerate(gts_here):
            if (img_id, idx) in matched_gts:
                continue
            if not class_agnostic and int(g["class_id"]) != int(p["class_id"]):
                continue
            iou = float(iou_xyxy(
                np.asarray([p["bbox_xyxy"]], dtype=np.float64),
                np.asarray([g["bbox_xyxy"]], dtype=np.float64),
            )[0, 0])
            if iou >= iou_thresh:
                candidates.append((iou, idx))
        if candidates:
            candidates.sort(reverse=True)
            _, best_idx = candidates[0]
            matched_gts.add((img_id, best_idx))
            tp += 1
        else:
            fp += 1

    fn = sum(len(v) for v in by_image.values()) - len(matched_gts)
    return tp, fp, fn


def compute_map_at_iou_range(
    predictions: list[dict],
    ground_truths: list[dict],
    iou_range: tuple[float, float] = (0.5, 0.95),
    step: float = 0.05,
    num_classes: int | None = None,
    class_agnostic: bool = False,
) -> float:
    """COCO-style mAP@[0.5:0.95] averaged over IoU thresholds."""
    thresholds = np.arange(iou_range[0], iou_range[1] + step / 2, step)
    aps = []
    for t in thresholds:
        out = compute_map(
            predictions, ground_truths,
            iou_thresh=float(t), num_classes=num_classes, class_agnostic=class_agnostic,
        )
        aps.append(out["mAP"])
    return float(np.mean(aps)) if aps else 0.0


# ---------------------------------------------------------------------------
# OCR metrics
# ---------------------------------------------------------------------------


def character_error_rate(pred: str, gt: str) -> float:
    """Levenshtein distance / len(gt)."""
    if not gt:
        return 0.0 if not pred else 1.0
    m, n = len(pred), len(gt)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if pred[i - 1] == gt[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )
    return dp[m][n] / max(len(gt), 1)


# ---------------------------------------------------------------------------
# Topology metrics
# ---------------------------------------------------------------------------


def edge_f1(pred_edges: set[tuple], gt_edges: set[tuple]) -> dict:
    """F1 over directed/undirected edge sets (caller normalizes order)."""
    if not pred_edges and not gt_edges:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "tp": 0, "fp": 0, "fn": 0}
    tp = len(pred_edges & gt_edges)
    fp = len(pred_edges - gt_edges)
    fn = len(gt_edges - pred_edges)
    precision = tp / max(tp + fp, 1e-9)
    recall = tp / max(tp + fn, 1e-9)
    f1 = 2 * precision * recall / max(precision + recall, 1e-9)
    return {
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "tp": tp, "fp": fp, "fn": fn,
    }
