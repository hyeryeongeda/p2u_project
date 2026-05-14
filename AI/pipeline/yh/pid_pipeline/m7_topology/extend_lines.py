# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/extend_lines.py
# License: MIT (Microsoft Corporation)
"""
Line extension utilities for graph construction.

extend_lines pads line endpoints by a fixed distance, computing the
extended endpoints by following the line's slope. Vertical lines are
handled as a special case (slope = math.inf, only y is extended).

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Algorithmic logic is unchanged.
"""

import math

from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m7_topology.extended_line_segment import ExtendedLineSegment


def get_slope_between_points(x1, y1, x2, y2):
    """Return the slope (Δy / Δx) between two points.

    Returns math.inf if the line is vertical (x_delta == 0).
    """
    x_delta = x2 - x1
    if x_delta == 0:
        return math.inf
    return (y2 - y1) / x_delta


def extend_lines(
        line_segments: list[LineSegment],
        line_segment_padding_default: float,
) -> list[ExtendedLineSegment]:
    """Extend each line segment by `line_segment_padding_default` on each side.

    The result is clamped to the unit range [0, 1] (normalized coordinates).
    Vertical lines are extended along y only; non-vertical lines are
    extended along x and the y is recomputed via slope-intercept (y = mx + b).

    :param line_segments: input list of normalized line segments.
    :param line_segment_padding_default: padding distance in normalized units.
    :return: list of ExtendedLineSegment with extended endpoints + slope.
    """
    padding = line_segment_padding_default
    extended_line_segments = []

    for line in line_segments:
        slope = get_slope_between_points(line.startX, line.startY,
                                         line.endX, line.endY)

        b = 0
        # If the slope is not infinite (i.e., the line is not vertical)
        if slope != math.inf:
            # Calculate the y-intercept (b) using the formula y = mx + b
            b = line.startY - slope * line.startX

        if slope == math.inf:
            # Vertical line case: Only adjust the top and bottom y-coordinates
            start_x = line.startX
            start_y = max(line.startY - padding, 0)
            end_x = line.endX
            end_y = min(line.endY + padding, 1)
        else:
            # Non-vertical line case: Adjust both the top
            # and bottom x-coordinates
            # Calculate the adjusted y-coordinate
            # using the slope-intercept form
            start_x = max(line.startX - padding, 0)
            start_y = slope * start_x + b
            end_x = min(line.endX + padding, 1)
            end_y = slope * end_x + b

        # Create a new ExtendedLineSegment object with
        # the adjusted coordinates and slope
        extended_line_segments.append(
            ExtendedLineSegment(
                startX=round(start_x, 5),
                startY=round(start_y, 5),
                endX=round(end_x, 5),
                endY=round(end_y, 5),
                slope=round(slope, 5)
            )
        )

    return extended_line_segments
