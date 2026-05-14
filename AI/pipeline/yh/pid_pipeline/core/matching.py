# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Greedy IoU matching between predicted Labels and ground-truth Labels.

Use this module whenever you need to compute True Positives / False
Positives / False Negatives for detection evaluation. The matching is
COCO-style greedy: sort candidate (pred, gt) pairs by IoU descending,
assign greedily, skipping already-matched indices.

Greedy is O(N·M log NM) and produces the same answer as Hungarian
assignment under an IoU gate in practice — at IoU threshold 0.5 the
per-pair winner is near-unique.

Inputs are ``list[Label]`` rather than raw tuples so the caller can rely
on the same pydantic model used elsewhere (M4b filter, M7 topology).
Class-aware matching (default) requires ``pred.label == gt.label``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m4_symbol.label import Label


def iou(a: BoundingBox, b: BoundingBox) -> float:
    """Intersection over Union between two axis-aligned bounding boxes."""
    x1 = max(a.topX, b.topX)
    y1 = max(a.topY, b.topY)
    x2 = min(a.bottomX, b.bottomX)
    y2 = min(a.bottomY, b.bottomY)
    iw = max(0.0, x2 - x1)
    ih = max(0.0, y2 - y1)
    inter = iw * ih
    area_a = max(0.0, a.bottomX - a.topX) * max(0.0, a.bottomY - a.topY)
    area_b = max(0.0, b.bottomX - b.topX) * max(0.0, b.bottomY - b.topY)
    union = area_a + area_b - inter
    if union <= 0.0:
        return 0.0
    return inter / union


@dataclass
class MatchResult:
    """Result of matching predictions to ground truth.

    tp: list of (pred_idx, gt_idx, iou) triples for each True Positive
    fp: list of pred indices that didn't match any GT (False Positives)
    fn: list of gt indices that no prediction covered (False Negatives)
    """
    tp: list[tuple[int, int, float]] = field(default_factory=list)
    fp: list[int] = field(default_factory=list)
    fn: list[int] = field(default_factory=list)

    def precision(self) -> float:
        denom = len(self.tp) + len(self.fp)
        return len(self.tp) / denom if denom else 0.0

    def recall(self) -> float:
        denom = len(self.tp) + len(self.fn)
        return len(self.tp) / denom if denom else 0.0

    def f1(self) -> float:
        p, r = self.precision(), self.recall()
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0


def match_detections_to_gt(
    preds: list[Label],
    gts: list[Label],
    iou_threshold: float = 0.5,
    class_agnostic: bool = False,
) -> MatchResult:
    """Match predicted Labels to GT Labels by IoU, greedy COCO-style.

    :param preds: Predicted labels (in any order).
    :param gts: Ground-truth labels.
    :param iou_threshold: Minimum IoU to count as a true positive.
    :param class_agnostic: If True, ignore label mismatch (bbox-only match).
    :return: A MatchResult with tp/fp/fn populated.
    """
    result = MatchResult()

    # Trivial edge cases
    if not preds and not gts:
        return result
    if not preds:
        result.fn = list(range(len(gts)))
        return result
    if not gts:
        result.fp = list(range(len(preds)))
        return result

    # Collect candidate triples (pred_idx, gt_idx, iou) above threshold
    candidates: list[tuple[int, int, float]] = []
    for i, p in enumerate(preds):
        for j, g in enumerate(gts):
            if not class_agnostic and p.label != g.label:
                continue
            v = iou(p, g)
            if v >= iou_threshold:
                candidates.append((i, j, v))

    # Sort by IoU descending
    candidates.sort(key=lambda t: t[2], reverse=True)

    matched_pred: set[int] = set()
    matched_gt: set[int] = set()
    for i, j, v in candidates:
        if i in matched_pred or j in matched_gt:
            continue
        result.tp.append((i, j, v))
        matched_pred.add(i)
        matched_gt.add(j)

    result.fp = [i for i in range(len(preds)) if i not in matched_pred]
    result.fn = [j for j in range(len(gts)) if j not in matched_gt]
    return result
