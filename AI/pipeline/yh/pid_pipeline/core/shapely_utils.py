# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/utils/shapely_utils.py
# License: MIT (Microsoft Corporation)
"""
Shapely-based geometric utilities used by the P&ID topology pipeline.

These helpers are pure functions over BoundingBox / LineSegment / shapely
primitives — no I/O, no Azure-specific dependencies.

Notes on changes from the original:
  - Imports updated to pid_pipeline.* paths.
  - BoundingBox.copy() replaced with BoundingBox.model_copy() for
    Pydantic v2 compatibility.
"""

import shapely

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m5_lines.line_segment import LineSegment


def is_high_overlap(
    polygon_1: shapely.Polygon,
    polygon_2: shapely.Polygon,
    area_threshold: float,
) -> bool:
    """Return True iff polygon_1 overlaps polygon_2 above the given ratio.

    The ratio is intersection_area / polygon_1.area, NOT IoU. polygon_1 is
    treated as the "reference" (e.g. text), polygon_2 as the container
    (e.g. symbol).
    """
    if not polygon_1.intersects(polygon_2):
        return False

    intersection = polygon_1.intersection(polygon_2)
    intersection_area = intersection.area
    polygon_1_area = polygon_1.area
    overlap_ratio = intersection_area / polygon_1_area

    return overlap_ratio > area_threshold


def bounding_box_to_polygon(bounding_box: BoundingBox) -> shapely.Polygon:
    """Convert a BoundingBox to a shapely.Polygon (rectangular)."""
    coords = (
        (bounding_box.topX, bounding_box.topY),
        (bounding_box.bottomX, bounding_box.topY),
        (bounding_box.bottomX, bounding_box.bottomY),
        (bounding_box.topX, bounding_box.bottomY),
    )
    return shapely.Polygon(coords)


def convert_line_to_line_string(line: LineSegment) -> shapely.LineString:
    """Convert a LineSegment to a shapely.LineString of two points."""
    return shapely.LineString(
        [(line.startX, line.startY), (line.endX, line.endY)]
    )


def get_polygon_sides(polygon: shapely.Polygon) -> list[shapely.LineString]:
    """
    Decompose a rectangular polygon into its 4 sides.

    When the shapely.Polygon represents a bounding box, this function
    returns the polygon sides in the following order:
      1. Top line
      2. Right line
      3. Bottom line
      4. Left line
    """
    b = polygon.boundary.coords
    linestrings_from_polygon = [
        shapely.LineString(b[k:k + 2]) for k in range(len(b) - 1)
    ]
    return linestrings_from_polygon


def is_high_overlap_in_horizontal_region(
    symbol1: shapely.Polygon,
    symbol2: shapely.Polygon,
    graph_symbol_to_symbol_overlap_region_threshold: float,
) -> bool:
    """Return True if symbol1 and symbol2 share a wide x-range overlap.

    The threshold is checked against EITHER symbol's x-extent (logical OR).
    """
    symbol1_x1 = symbol1.exterior.coords[0][0]
    symbol1_x2 = symbol1.exterior.coords[2][0]

    symbol2_x1 = symbol2.exterior.coords[0][0]
    symbol2_x2 = symbol2.exterior.coords[2][0]

    # check that x1 and x2 are in the right orientation
    if symbol1_x1 > symbol1_x2:
        symbol1_x1, symbol1_x2 = symbol1_x2, symbol1_x1

    if symbol2_x1 > symbol2_x2:
        symbol2_x1, symbol2_x2 = symbol2_x2, symbol2_x1

    symbol1_x_dist = symbol1_x2 - symbol1_x1
    symbol2_x_dist = symbol2_x2 - symbol2_x1

    x_intersection_region = min(symbol1_x2, symbol2_x2) - max(symbol1_x1, symbol2_x1)

    if (x_intersection_region) / symbol1_x_dist >= graph_symbol_to_symbol_overlap_region_threshold:
        return True

    if (x_intersection_region) / symbol2_x_dist >= graph_symbol_to_symbol_overlap_region_threshold:
        return True

    return False


def is_high_overlap_in_vertical_region(
    symbol1: shapely.Polygon,
    symbol2: shapely.Polygon,
    graph_symbol_to_symbol_overlap_region_threshold: float,
) -> bool:
    """Return True if symbol1 and symbol2 share a wide y-range overlap.

    The threshold is checked against EITHER symbol's y-extent (logical OR).
    """
    symbol1_y1 = symbol1.exterior.coords[0][1]
    symbol1_y2 = symbol1.exterior.coords[2][1]

    symbol2_y1 = symbol2.exterior.coords[0][1]
    symbol2_y2 = symbol2.exterior.coords[2][1]

    # check that y1 and y2 are in the right orientation
    if symbol1_y1 > symbol1_y2:
        symbol1_y1, symbol1_y2 = symbol1_y2, symbol1_y1

    if symbol2_y1 > symbol2_y2:
        symbol2_y1, symbol2_y2 = symbol2_y2, symbol2_y1

    symbol1_y_dist = symbol1_y2 - symbol1_y1
    symbol2_y_dist = symbol2_y2 - symbol2_y1

    y_intersection_region = min(symbol1_y2, symbol2_y2) - max(symbol1_y1, symbol2_y1)

    if (y_intersection_region / symbol1_y_dist) >= graph_symbol_to_symbol_overlap_region_threshold:
        return True

    if (y_intersection_region / symbol2_y_dist) >= graph_symbol_to_symbol_overlap_region_threshold:
        return True

    return False


def horizontal_shape_padding(
    bounding_box: BoundingBox,
    padding_distance: float,
) -> shapely.Polygon:
    """Return a polygon expanded horizontally by padding_distance/2 on each side.

    The original BoundingBox is NOT mutated.
    """
    shape_padding = padding_distance / 2
    bounding_box_copy = bounding_box.model_copy()
    bounding_box_copy.bottomX = bounding_box_copy.bottomX + shape_padding
    bounding_box_copy.topX = bounding_box_copy.topX - shape_padding

    return bounding_box_to_polygon(bounding_box_copy)


def vertical_shape_padding(
    bounding_box: BoundingBox,
    padding_distance: float,
) -> shapely.Polygon:
    """Return a polygon expanded vertically by padding_distance/2 on each side.

    The original BoundingBox is NOT mutated.
    """
    shape_padding = padding_distance / 2
    bounding_box_copy = bounding_box.model_copy()
    bounding_box_copy.bottomY = bounding_box_copy.bottomY + shape_padding
    bounding_box_copy.topY = bounding_box_copy.topY - shape_padding

    return bounding_box_to_polygon(bounding_box_copy)
