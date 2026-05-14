# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""High-level wrapper around M5 line detection for API consumers.

The low-level preprocessor and Hough detector already live in:
  - ``pid_pipeline.m5_lines.line_preprocessor.LineDetectionImagePreprocessor``
  - ``pid_pipeline.m5_lines.line_detector.detect_line_segments``

This module bundles the two so the FastAPI layer can call a single
function with sensible defaults and optional downscaling.

Output line coordinates are always normalized to [0, 1] against the
original image dimensions, so the frontend can render them without
caring about any internal downscale.
"""

from __future__ import annotations

import cv2
import numpy as np

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m5_lines.line_detector import detect_line_segments
from pid_pipeline.m5_lines.line_preprocessor import LineDetectionImagePreprocessor
from pid_pipeline.m5_lines.line_segment import LineSegment


DEFAULT_HOUGH: dict = {
    "max_line_gap": 10,
    "threshold": 80,
    "min_line_length": 40,
    "rho": 1.0,
    "theta_param": 180.0,
}


def _scale_bboxes(bboxes: list[BoundingBox], scale: float) -> list[BoundingBox]:
    return [
        BoundingBox(
            topX=b.topX * scale,
            topY=b.topY * scale,
            bottomX=b.bottomX * scale,
            bottomY=b.bottomY * scale,
        )
        for b in bboxes
    ]


def detect_lines(
    image_bytes: bytes,
    image_w: int,
    image_h: int,
    symbol_bboxes: list[BoundingBox] | None = None,
    text_bboxes: list[BoundingBox] | None = None,
    apply_thinning: bool = True,
    downscale: float | None = None,
    hough: dict | None = None,
    pid_id: str = "pid",
) -> list[LineSegment]:
    """Run the full M5 pipeline: preprocess → (thin) → Hough → list[LineSegment].

    :param image_bytes: Raw bytes of a JPEG/PNG (original dimensions).
    :param image_w: Original image width (pixels).
    :param image_h: Original image height (pixels).
    :param symbol_bboxes: Symbol bounding boxes to mask out before detection.
        Must be in the ORIGINAL pixel coord space; will be scaled internally
        if ``downscale`` is set.
    :param text_bboxes: Text bounding boxes to mask out. Same coord space.
    :param apply_thinning: If True, run Zhang-Suen thinning before Hough.
    :param downscale: Optional factor in (0, 1] applied to the decoded image
        before preprocessing. Reduces Hough compute. The returned LineSegment
        coords are already normalized, so the caller sees no difference.
    :param hough: Override DEFAULT_HOUGH parameters.
    :param pid_id: Opaque id forwarded to ``detect_line_segments`` for logs.
    :return: list[LineSegment] with coordinates normalized to [0, 1].
    """
    if downscale is not None and not (0.0 < downscale <= 1.0):
        raise ValueError("downscale must be in (0, 1]")

    symbol_bboxes = list(symbol_bboxes or [])
    text_bboxes = list(text_bboxes or [])
    h_params = {**DEFAULT_HOUGH, **(hough or {})}

    # If downscaling, decode → resize → re-encode so LineDetectionImagePreprocessor
    # keeps taking bytes as input (its API is byte-oriented).
    if downscale is not None and downscale < 1.0:
        raw = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
        if raw is None:
            raise ValueError("Failed to decode image bytes")
        new_w = max(1, int(round(image_w * downscale)))
        new_h = max(1, int(round(image_h * downscale)))
        raw_small = cv2.resize(raw, (new_w, new_h), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".png", raw_small)
        if not ok:
            raise RuntimeError("Failed to re-encode resized image")
        work_bytes = buf.tobytes()
        work_w, work_h = new_w, new_h
        symbol_bboxes_scaled = _scale_bboxes(symbol_bboxes, downscale)
        text_bboxes_scaled = _scale_bboxes(text_bboxes, downscale)
    else:
        work_bytes = image_bytes
        work_w, work_h = image_w, image_h
        symbol_bboxes_scaled = symbol_bboxes
        text_bboxes_scaled = text_bboxes

    # Preprocess (binarize + mask symbols/text)
    binary = LineDetectionImagePreprocessor.preprocess(
        work_bytes, symbol_bboxes_scaled, text_bboxes_scaled,
    )
    if apply_thinning:
        binary = LineDetectionImagePreprocessor.apply_thinning(binary)

    # Detect — coords come back normalized [0,1] against (work_w, work_h)
    # which is equivalent to [0,1] against (image_w, image_h), so no fix-up.
    return detect_line_segments(
        pid_id=pid_id,
        preprocessed_image=binary,
        image_height=work_h,
        image_width=work_w,
        max_line_gap=int(h_params["max_line_gap"]),
        threshold=int(h_params["threshold"]),
        min_line_length=int(h_params["min_line_length"]),
        rho=float(h_params["rho"]),
        theta_param=float(h_params["theta_param"]),
        bounding_box_inclusive=None,
    )
