# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/line_detection/line_segment.py
# License: MIT (Microsoft Corporation)
"""Line segment model produced by the M5 Hough line detector."""

from pydantic import BaseModel


class LineSegment(BaseModel):
    """
    A straight line segment detected on a P&ID image.

    Coordinates are in image pixel space (or normalized [0,1] depending on
    the producing module).
    """

    startX: float
    startY: float
    endX: float
    endY: float
