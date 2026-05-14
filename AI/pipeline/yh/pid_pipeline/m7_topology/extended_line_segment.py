# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/graph_construction/extended_line_segment.py
# License: MIT (Microsoft Corporation)
"""ExtendedLineSegment model — LineSegment plus a slope field."""

from pid_pipeline.m5_lines.line_segment import LineSegment


class ExtendedLineSegment(LineSegment):
    """
    A LineSegment extended with a slope value (used by extend_lines).

    Inherits the four endpoint coordinates (startX, startY, endX, endY)
    from LineSegment and adds:
        - slope: the line slope (math.inf for vertical lines)
    """
    slope: float
