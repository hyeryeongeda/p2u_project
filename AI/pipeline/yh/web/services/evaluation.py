# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Per-sample evaluation glue for the FastAPI layer.

Given a val sample id and a set of YOLO predictions, this module:
  1. Resolves the ground-truth .txt path under data/raw/digitize_pid/labels/val/
  2. Loads the GT into ``list[Label]`` via ``load_yolo_gt``
  3. Matches preds ↔ gts via ``match_detections_to_gt``
  4. Packages a JSON-ready dict with tp/fp/fn + precision/recall/f1
"""

from __future__ import annotations

from pathlib import Path

from pid_pipeline.core.gt_loader import load_yolo_gt
from pid_pipeline.core.matching import match_detections_to_gt
from pid_pipeline.m4_symbol.label import Label


def evaluate_val_sample(
    sample_id: str,
    preds: list[Label],
    class_names: list[str],
    image_w: int,
    image_h: int,
    val_label_dir: Path,
    iou_threshold: float = 0.5,
) -> dict | None:
    """Match YOLO predictions against on-disk GT labels for a val sample.

    :param sample_id: Must start with ``val_``; otherwise returns None.
        ``val_100`` → reads label at ``val_label_dir / "100.txt"``.
    :param preds: Predictions in pixel coords (from YoloDetector).
    :param class_names: The 32-class vocabulary used by YOLO + GT.
    :param image_w, image_h: Source image pixel dimensions.
    :param val_label_dir: Directory containing ``<stem>.txt`` GT files.
    :param iou_threshold: Min IoU to count a prediction as a true positive.
    :return: Dict with keys gt / tp / fp / fn / metrics; None for non-val.
    """
    if not sample_id.startswith("val_"):
        return None
    stem = sample_id[4:]
    label_path = Path(val_label_dir) / f"{stem}.txt"

    gts = load_yolo_gt(label_path, class_names, image_w, image_h)
    match = match_detections_to_gt(preds, gts, iou_threshold=iou_threshold)

    return {
        "gt": [g.model_dump() for g in gts],
        "tp": [{"pred_id": i, "gt_id": j, "iou": round(v, 4)}
               for (i, j, v) in match.tp],
        "fp": list(match.fp),
        "fn": list(match.fn),
        "metrics": {
            "precision": round(match.precision(), 4),
            "recall": round(match.recall(), 4),
            "f1": round(match.f1(), 4),
            "iou_threshold": iou_threshold,
        },
    }
