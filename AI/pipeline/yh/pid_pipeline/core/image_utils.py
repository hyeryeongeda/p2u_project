# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/utils/image_utils.py
# License: MIT (Microsoft Corporation)
"""
Image coordinate utilities and bounding-box validation helpers.

Pure functions over numpy arrays, image bytes, and BoundingBox instances.
No I/O outside of cv2.imdecode (which only parses an in-memory bytes buffer).
"""

from typing import Optional, Tuple

import cv2
import numpy as np

from pid_pipeline.core.bounding_box import BoundingBox


def denormalize_coordinates(
    x1: float,
    x2: float,
    y1: float,
    y2: float,
    image_height: int,
    image_width: int,
) -> Tuple[int, int, int, int]:
    """Denormalize (0..1) coordinates back to integer pixel coordinates.

    Note: the parameter order is (x1, x2, y1, y2), NOT (x1, y1, x2, y2).
    Returned tuple order: (x1_px, x2_px, y1_px, y2_px).
    """
    return (
        int(x1 * image_width),
        int(x2 * image_width),
        int(y1 * image_height),
        int(y2 * image_height),
    )


def normalize_coordinates(
    top_x: float,
    top_y: float,
    bottom_x: float,
    bottom_y: float,
    height: int,
    width: int,
) -> Tuple[float, float, float, float]:
    """Normalize pixel coordinates into the [0, 1] range.

    Returned tuple order: (top_x, top_y, bottom_x, bottom_y).
    """
    return (
        top_x / width,
        top_y / height,
        bottom_x / width,
        bottom_y / height,
    )


def get_image_dimensions(image_bytes: bytes) -> Tuple[int, int]:
    """Decode an image from bytes and return its (height, width)."""
    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), -1)
    h, w = image.shape[:2]
    return h, w


def validate_normalized_bounding_box(bounding_box: BoundingBox) -> None:
    """Raise ValueError if a BoundingBox is not a valid normalized box.

    Valid means: each coordinate is in [0, 1] AND topX <= bottomX AND
    topY <= bottomY.
    """
    def _is_valid(coordinate: float) -> bool:
        if coordinate < 0 or coordinate > 1:
            return False
        return True

    if not _is_valid(bounding_box.topX) or \
       not _is_valid(bounding_box.topY) or \
       not _is_valid(bounding_box.bottomX) or \
       not _is_valid(bounding_box.bottomY) or \
       bounding_box.topX > bounding_box.bottomX or \
       bounding_box.topY > bounding_box.bottomY:
        raise ValueError(
            'Invalid bounding_box_inclusive coordinates. '
            'Normalized coordinates must be between 0 and 1.'
        )


def is_data_element_within_bounding_box(
    bounding_box_inclusive: Optional[BoundingBox],
    topX: float,
    topY: float,
    bottomX: float,
    bottomY: float,
) -> bool:
    """Return True if (topX,topY,bottomX,bottomY) lies entirely within the
    inclusive bounding box, OR if the inclusive box is None (no filter).
    """
    if bounding_box_inclusive is None or (
        topX >= bounding_box_inclusive.topX
        and bottomX <= bounding_box_inclusive.bottomX
        and topY >= bounding_box_inclusive.topY
        and bottomY <= bounding_box_inclusive.bottomY
    ):
        return True

    return False
