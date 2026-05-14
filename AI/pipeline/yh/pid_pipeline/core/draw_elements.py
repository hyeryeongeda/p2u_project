# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/draw_elements.py
# License: MIT (Microsoft Corporation)
"""
Drawing utilities for visualizing detection results on a P&ID image.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - All drawing logic is unchanged.
"""

from typing import Optional

import cv2
import numpy as np

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.core.image_details import ImageDetails
from pid_pipeline.core.image_utils import denormalize_coordinates
from pid_pipeline.m5_lines.line_segment import LineSegment

VALID_COLOR = (0, 155, 0)
INVALID_COLOR = (0, 0, 255)
BOX_THICKNESS = 2
FONT_SCALE = 0.5
FONT_THICKNESS = 2
LINE_THICKNESS = 2


def draw_annotation_on_image(
    id: Optional[int],
    image: bytes,
    image_details: ImageDetails,
    bounding_box: BoundingBox,
    label: Optional[str],
    valid_bit: Optional[int],
    valid_color: tuple,
    invalid_color: tuple,
):
    """Draw a single annotation (rectangle + label) on a cv2 image in-place.

    :param id: Optional integer id displayed before the label.
    :param image: cv2 image (numpy ndarray) — mutated in place.
    :param image_details: width/height context for denormalizing coordinates.
    :param bounding_box: normalized BoundingBox in [0, 1].
    :param label: Optional class label string.
    :param valid_bit: Optional 1/0 flag selecting valid/invalid color.
    :param valid_color: BGR tuple for the "valid" case.
    :param invalid_color: BGR tuple for the "invalid" case.
    """
    # get the bounding box coordinates
    bottomX, topX, bottomY, topY = denormalize_coordinates(
            bounding_box.bottomX,
            bounding_box.topX,
            bounding_box.bottomY,
            bounding_box.topY,
            image_details.height,
            image_details.width)

    x1 = int(topX)
    x2 = int(bottomX)
    y1 = int(topY)
    y2 = int(bottomY)

    if valid_bit is None:
        color = valid_color if label else invalid_color
    else:
        color = valid_color if valid_bit == 1 else invalid_color
    label = label or ''
    label = f'{id}: {label}' if id is not None else label

    # draw the bounding box
    cv2.rectangle(image, (x1, y1), (x2, y2), color, BOX_THICKNESS)
    cv2.putText(image, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, FONT_SCALE, color, FONT_THICKNESS)


def draw_line(
        image: bytes,
        image_details: ImageDetails,
        line_segment: LineSegment,
        color: tuple,
):
    """Draw a single line segment on a cv2 image in-place."""
    x1, x2, y1, y2 = denormalize_coordinates(
        line_segment.startX,
        line_segment.endX,
        line_segment.startY,
        line_segment.endY,
        image_details.height,
        image_details.width)

    cv2.line(image, (x1, y1), (x2, y2), color, LINE_THICKNESS)


def draw_bounding_boxes(
    image_bytes: bytes,
    image_details: ImageDetails,
    ids: Optional[list[int]],
    bounding_boxes: list[BoundingBox],
    annotations: list[Optional[str]],
    valid_bit_array: Optional[list[int]] = None,
):
    """Decode bytes and draw a batch of annotated bounding boxes on the image.

    :return: cv2 image with all bounding boxes drawn.
    :raises ValueError: if any input list length mismatches bounding_boxes.
    """
    if len(bounding_boxes) != len(annotations):
        raise ValueError('The number of bounding boxes must match the number of annotations.')

    ids = ids if ids else [None] * len(bounding_boxes)

    if len(ids) != len(bounding_boxes):
        raise ValueError('The number of ids must match the number of bounding boxes.')

    valid_bit_array = valid_bit_array if valid_bit_array else [None] * len(bounding_boxes)

    if len(valid_bit_array) != len(bounding_boxes):
        raise ValueError('The number of valid bit arrays must match the number of bounding boxes.')

    # convert the bytes to a cv2 image
    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    for id, bounding_box, label, valid_bit in zip(ids, bounding_boxes, annotations, valid_bit_array):
        draw_annotation_on_image(
            id,
            image,
            image_details,
            bounding_box,
            label,
            valid_bit,
            VALID_COLOR,
            INVALID_COLOR)

    return image
