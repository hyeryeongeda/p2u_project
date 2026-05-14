# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Load YOLO-format ground-truth labels (.txt) into pid-pipeline Labels.

YOLO label files list one box per line::

    class_id cx cy w h     # all floats in [0, 1], normalized

This module converts such a file to a ``list[Label]`` in pixel
coordinates given the image width/height, so downstream matching code
can compare predictions against GT on the same coordinate system.
"""

from __future__ import annotations

from pathlib import Path

from pid_pipeline.m4_symbol.label import Label


def load_yolo_gt(
    label_path: Path,
    class_names: list[str],
    image_width: int,
    image_height: int,
) -> list[Label]:
    """Parse a YOLO .txt into pid_pipeline Labels.

    :param label_path: Path to ``<stem>.txt``. If missing, returns [].
    :param class_names: List of class names indexed by YOLO class id.
    :param image_width, image_height: Pixel dimensions of the source image.
    :return: list[Label] with (topX, topY, bottomX, bottomY) in pixels.
    :raises IndexError: if a class id is out of range for class_names.
    :raises ValueError: if a line has the wrong number of fields.
    """
    label_path = Path(label_path)
    if not label_path.exists():
        return []

    text = label_path.read_text(encoding="utf-8").strip()
    if not text:
        return []

    labels: list[Label] = []
    for i, line in enumerate(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(
                f"{label_path}: line {i} has {len(parts)} fields, expected 5"
            )
        cls_id = int(parts[0])
        if cls_id < 0 or cls_id >= len(class_names):
            raise IndexError(
                f"{label_path}: class id {cls_id} out of range "
                f"(len(class_names)={len(class_names)})"
            )
        cx = float(parts[1]) * image_width
        cy = float(parts[2]) * image_height
        w = float(parts[3]) * image_width
        h = float(parts[4]) * image_height
        labels.append(Label(
            id=i,
            label=class_names[cls_id],
            score=None,
            topX=cx - w / 2,
            topY=cy - h / 2,
            bottomX=cx + w / 2,
            bottomY=cy + h / 2,
        ))
    return labels
