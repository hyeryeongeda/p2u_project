# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/line_detection/line_segments_service.py
# License: MIT (Microsoft Corporation)
"""
Hough-transform-based line segment detection for P&ID images.

The detect_line_segments function takes a preprocessed binary image
(typically the output of LineDetectionImagePreprocessor.preprocess +
optionally apply_thinning) and uses cv2.HoughLinesP to find straight
line segments. Detected segments are normalized to [0, 1] coordinates
and optionally filtered to those lying entirely within an inclusive
bounding box (used to crop out legend / outer-border lines).

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Azure-specific `from logger_config import get_logger` replaced with
      standard-library logging.
    - The original CLI __main__ block (argparse + Azure blob storage) has
      been omitted; only the library function is ported.
    - Added a None-check for cv2.HoughLinesP result to handle blank or
      featureless input images gracefully (originally crashed with TypeError).
    - Algorithmic logic is otherwise unchanged.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

import cv2
import numpy as np

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.core.image_utils import is_data_element_within_bounding_box
from pid_pipeline.m5_lines.line_segment import LineSegment

logger = logging.getLogger(__name__)


def detect_line_segments(
    pid_id: str,
    preprocessed_image: np.ndarray,
    image_height: int,
    image_width: int,
    max_line_gap: int,
    threshold: int,
    min_line_length: int,
    rho: float,
    theta_param: float,
    bounding_box_inclusive: Optional[BoundingBox],
) -> list[LineSegment]:
    """
    Detect line segments in a preprocessed image using the Hough transform.

    :param pid_id: P&ID identifier (used for logging context; required by
        the original signature even though it is not directly logged here).
    :param preprocessed_image: Binary preprocessed image (single channel).
    :param image_height: Image height in pixels.
    :param image_width: Image width in pixels.
    :param max_line_gap: Maximum allowed gap between line segments to treat
        them as a single line.
    :param threshold: Accumulator threshold parameter — only lines with
        more than `threshold` votes are returned.
    :param min_line_length: Minimum line length in pixels (shorter ones rejected).
    :param rho: Distance resolution of the accumulator in pixels.
    :param theta_param: Angle resolution divisor — actual theta = pi / theta_param.
    :param bounding_box_inclusive: Optional bbox to crop noise; only lines
        entirely within this box are returned. Pass None to disable filtering.
    :return: A list of LineSegment instances with normalized [0, 1] coordinates.
    """
    logger.info('Starting to detect line segments using Hough transform')

    start = time.perf_counter()

    # Apply the Hough line transform to detect lines
    # rho: Distance resolution of the accumulator in pixels.
    # theta: Angle resolution of the accumulator in radians.
    # threshold: Accumulator threshold parameter.
    # Only those lines are returned that get enough votes ( >threshold ).
    # minLineLength: Minimum line length.
    # Line segments shorter than this are rejected.
    # maxLineGap: Maximum allowed gap between line segments
    # to treat them as a single line.
    hough_results_line_segments = cv2.HoughLinesP(
        preprocessed_image, rho=rho,
        theta=np.pi / theta_param,
        threshold=threshold,
        minLineLength=min_line_length,
        maxLineGap=max_line_gap
    )

    output_line_segments: list[LineSegment] = []

    # Hardening: HoughLinesP returns None when no lines are detected.
    # The original code crashed with TypeError on blank/featureless images.
    if hough_results_line_segments is None:
        end = time.perf_counter()
        logger.info('No line segments detected after {:.4f} seconds'
                    .format(end - start))
        return output_line_segments

    for line in hough_results_line_segments:
        x1, y1, x2, y2 = line[0]

        '''sorting start and end points of the line segment such that
        left most point is start and right most is end for horizontal lines
        and top most point is start and bottom most is end for vertical lines
        this will help with line flow'''
        # Check if the line segment is horizontal
        if y1 == y2:
            if x1 > x2:
                x1, x2 = x2, x1
                y1, y2 = y2, y1
        # Check if the line segment is vertical
        elif x1 == x2:
            if y1 > y2:
                x1, x2 = x2, x1
                y1, y2 = y2, y1
        # The line segment is angled
        else:
            if x1 > x2:
                x1, x2 = x2, x1
                y1, y2 = y2, y1
            elif x1 == x2 and y1 > y2:
                x1, x2 = x2, x1
                y1, y2 = y2, y1

        '''include lines that are within defined
        bounding box's coordinates (topX, topY, bottomX and bottomY)
        to avoid noise for line detection'''
        if is_data_element_within_bounding_box(bounding_box_inclusive, x1, y1, x2, y2):
            # Add the detected line to the list of line segments
            # and also normalise the coordinates
            output_line_segments.append(LineSegment(
                startX=x1 / image_width,
                startY=y1 / image_height,
                endX=x2 / image_width,
                endY=y2 / image_height
            ))

    end = time.perf_counter()

    logger.info('Completed detecting line segments after {:.4f} seconds'
                .format(end - start))

    return output_line_segments
