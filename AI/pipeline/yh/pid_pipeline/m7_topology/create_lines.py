# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/create_lines.py
# License: MIT (Microsoft Corporation)
"""
Helpers that synthesize new LineSegment objects between text boxes,
symbol boxes, and other lines during graph construction.

4 functions:
    - create_line_from_boundingbox: extend a line across a text bbox
    - create_line_from_symbol:      snap a line endpoint to a symbol bbox edge
    - create_line_from_line:        connect two lines via their nearest endpoints
    - create_line_between_two_boundingbox: connect two bbox centers

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Algorithmic logic is unchanged.
    - The original camelCase parameter name `boundingBox` is preserved
      for compatibility.
"""

from shapely import LineString, Point

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m5_lines.line_segment import LineSegment


def create_line_from_boundingbox(boundingBox: BoundingBox, line: LineSegment) -> LineSegment:
    """
    Create a line that crosses a text bounding box, extending the input
    line endpoint by the bounding box's width or height.

    :param boundingBox: The text bounding box.
    :param line: The line segment connecting to the box.
    :return: A new LineSegment crossing the box.
    """
    # Checking if line connected from the left of the text
    if line.startX < boundingBox.topX:
        return LineSegment(
            startX=line.endX,
            startY=line.endY,
            endX=line.endX + (boundingBox.bottomX - boundingBox.topX),
            endY=line.endY
        )
    # Checking if line connected from the right of the text
    elif line.endX > boundingBox.bottomX:
        return LineSegment(
            startX=line.startX - (boundingBox.bottomX - boundingBox.topX),
            startY=line.startY,
            endX=line.startX,
            endY=line.startY
        )
    # Checking if line connected from the top of the text
    elif line.startY < boundingBox.topY:
        return LineSegment(
            startX=line.endX,
            startY=line.endY,
            endX=line.endX,
            endY=line.endY + (boundingBox.bottomY - boundingBox.topY)
        )
    # Els line connected from the bottom of the text
    else:
        return LineSegment(
            startX=line.startX,
            startY=line.startY - (boundingBox.bottomY - boundingBox.topY),
            endX=line.startX,
            endY=line.startY
        )


def create_line_from_symbol(boundingBox: BoundingBox, line: LineSegment) -> LineSegment:
    """
    Create a line that snaps a line endpoint to the appropriate edge of
    a symbol bounding box.

    :param boundingBox: The symbol bounding box.
    :param line: The line segment connecting to the symbol.
    :return: A new LineSegment ending on the symbol's edge.
    """
    # Checking if line connected from the left of the symbol
    if line.startX < boundingBox.topX:
        return LineSegment(
            startX=line.endX,
            startY=line.endY,
            endX=boundingBox.topX,
            endY=line.endY
        )
    # Checking if line connected from the right of the symbol
    elif line.endX > boundingBox.bottomX:
        return LineSegment(
            startX=boundingBox.bottomX,
            startY=line.startY,
            endX=line.startX,
            endY=line.startY
        )
    # Checking if line connected from the top of the symbol
    elif line.startY < boundingBox.topY:
        return LineSegment(
            startX=line.endX,
            startY=line.endY,
            endX=line.endX,
            endY=boundingBox.topY
        )
    # Els line connected from the bottom of the symbol
    else:
        return LineSegment(
            startX=line.startX,
            startY=boundingBox.bottomY,
            endX=line.startX,
            endY=line.startY
        )


def create_line_from_line(line1: LineSegment, line2: LineSegment) -> LineSegment:
    """
    Create a connecting line between two lines, choosing the nearest
    endpoints from each line.

    Uses shapely Point/LineString to compute the nearest endpoint pair.
    The new line is sorted so that startX/startY is the leftmost/topmost.

    :param line1: First line segment.
    :param line2: Second line segment.
    :return: A new LineSegment connecting the closest endpoints.
    """
    # Checking if line connected from the left of the text
    start_l1 = Point(line1.startX, line1.startY)
    end_l1 = Point(line1.endX, line1.endY)
    start_l2 = Point(line2.startX, line2.startY)
    end_l2 = Point(line2.endX, line2.endY)

    line_1 = LineString([(line1.startX, line1.startY), (line1.endX, line1.endY)])
    line_2 = LineString([(line2.startX, line2.startY), (line2.endX, line2.endY)])

    # We need to connect the lines from the closes points
    if start_l1.distance(line_2) < end_l1.distance(line_2):
        new_start = start_l1
    else:
        new_start = end_l1

    if start_l2.distance(line_1) < end_l2.distance(line_1):
        new_end = start_l2
    else:
        new_end = end_l2

    # make sure start point for thew new line is the most left/top point
    if new_start.x > new_end.x or (new_start.x == new_end.x and new_start.y > new_end.y):
        new_line = LineSegment(
            startX=new_end.x,
            startY=new_end.y,
            endX=new_start.x,
            endY=new_start.y
        )
    else:
        new_line = LineSegment(
            startX=new_start.x,
            startY=new_start.y,
            endX=new_end.x,
            endY=new_end.y
        )
    return new_line


def create_line_between_two_boundingbox(box1: BoundingBox, box2: BoundingBox) -> LineSegment:
    """
    Create a line connecting the centers of two bounding boxes.

    :param box1: First bounding box.
    :param box2: Second bounding box.
    :return: A LineSegment from box1 center to box2 center.
    """
    return LineSegment(
        startX=(box1.topX + box1.bottomX) / 2,
        startY=(box1.topY + box1.bottomY) / 2,
        endX=(box2.topX + box2.bottomX) / 2,
        endY=(box2.topY + box2.bottomY) / 2)
