# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/create_line_connection_candidates.py
# License: MIT (Microsoft Corporation)
"""Create line connection candidates for graph construction.

For each line segment, find the closest symbol, text, and line at both
the start and end points. Returns a dict keyed by ``str(line_index)``
whose values are ``{"start": candidate_dict, "end": candidate_dict}``.

Changes from the original:
    - ``ProcessPoolExecutor`` parallelism removed — single-threaded loop.
    - ``ConnectionCandidate`` pydantic model replaced with plain dicts
      using module-level key constants.
    - ``config.*`` references replaced with function parameters.
    - ``logger_config`` replaced with ``logging.getLogger``.
    - Pydantic v1 ``.dict()`` not used (dicts built directly).
    - Algorithmic logic is otherwise unchanged.
"""

from __future__ import annotations

import logging
from typing import Any

from shapely import Point

from pid_pipeline.core.shapely_utils import (
    bounding_box_to_polygon,
    convert_line_to_line_string,
)
from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m6_ocr.symbol_and_text_associated import SymbolAndTextAssociated
from pid_pipeline.m6_ocr.text_recognized import TextRecognized
from pid_pipeline.m7_topology.extended_line_segment import ExtendedLineSegment
from pid_pipeline.m7_topology.graph_node_type import GraphNodeType

logger = logging.getLogger(__name__)

# ── dict key constants (replaces ConnectionCandidate pydantic model) ──
CANDIDATE_NODE = "node"
CANDIDATE_TYPE = "type"
CANDIDATE_DISTANCE = "distance"
CANDIDATE_INTERSECTION = "intersection"


def _empty_candidate() -> dict[str, Any]:
    """Return a blank connection candidate dict."""
    return {
        CANDIDATE_NODE: None,
        CANDIDATE_TYPE: GraphNodeType.unknown,
        CANDIDATE_DISTANCE: None,
        CANDIDATE_INTERSECTION: False,
    }


# =====================================================================
# Public API
# =====================================================================

def create_line_connection_candidates(
    line_segments: list[LineSegment],
    extended_lines: list[ExtendedLineSegment],
    text_and_symbols_associated_list: list[SymbolAndTextAssociated],
    text_results: list[TextRecognized],
    graph_line_buffer: float,
    graph_distance_threshold_for_symbols: float,
    graph_distance_threshold_for_text: float,
    graph_distance_threshold_for_lines: float,
) -> dict:
    """Create connection candidates for every line segment.

    For each line, finds the closest symbol, text, and line at both
    the start and end points.  Returns ``{str(line_index): {"start": ..., "end": ...}}``.
    """
    if len(line_segments) == 0:
        return {}

    logger.debug("Starting candidate matching on %d line segments...", len(line_segments))
    zip_lines = list(zip(line_segments, extended_lines))

    line_connection_candidates: dict = {}
    for source_line_index in range(len(line_segments)):
        result = _process_line_segment(
            source_line_index,
            line_segments[source_line_index],
            extended_lines[source_line_index],
            text_and_symbols_associated_list,
            text_results,
            zip_lines,
            graph_line_buffer,
            graph_distance_threshold_for_symbols,
            graph_distance_threshold_for_text,
            graph_distance_threshold_for_lines,
        )
        line_connection_candidates[str(source_line_index)] = result

    return line_connection_candidates


# =====================================================================
# Private helpers
# =====================================================================

def _process_line_segment(
    source_line_index: int,
    source_line_segment: LineSegment,
    source_extended_line_segment: ExtendedLineSegment,
    text_and_symbols_associated_list: list[SymbolAndTextAssociated],
    text_results: list[TextRecognized],
    zip_lines: list[tuple[LineSegment, ExtendedLineSegment]],
    graph_line_buffer: float,
    graph_distance_threshold_for_symbols: float,
    graph_distance_threshold_for_text: float,
    graph_distance_threshold_for_lines: float,
) -> dict:
    """Compute start/end connection candidates for a single line segment."""
    # Create buffered polygon for extended line
    source_line_polygon_extended = convert_line_to_line_string(source_extended_line_segment)
    source_line_polygon_extended = source_line_polygon_extended.buffer(graph_line_buffer)

    source_start_point = Point(source_line_segment.startX, source_line_segment.startY)
    source_end_point = Point(source_line_segment.endX, source_line_segment.endY)

    current_connection_candidates: dict = {
        "start": _empty_candidate(),
        "end": _empty_candidate(),
    }

    # Candidate matching: line → symbol
    for symbol_data in text_and_symbols_associated_list:
        current_connection_candidates = _create_line_connection_candidates_helper(
            symbol_data,
            str(symbol_data.id),
            source_line_polygon_extended,
            source_start_point,
            source_end_point,
            GraphNodeType.symbol,
            graph_distance_threshold_for_symbols,
            current_connection_candidates,
        )

    # Candidate matching: line → text
    for i, text_data in enumerate(text_results):
        current_connection_candidates = _create_line_connection_candidates_helper(
            text_data,
            str(i),
            source_line_polygon_extended,
            source_start_point,
            source_end_point,
            GraphNodeType.text,
            graph_distance_threshold_for_text,
            current_connection_candidates,
        )

    # Candidate matching: line → line
    for target_line_index, (target_line_segment, target_extended_line_segment) in enumerate(zip_lines):
        current_connection_candidates = _create_line_to_line_connection_candidates(
            target_line_segment,
            target_extended_line_segment,
            str(target_line_index),
            str(source_line_index),
            source_line_polygon_extended,
            source_start_point,
            source_end_point,
            current_connection_candidates,
            graph_distance_threshold_for_lines,
            graph_line_buffer,
        )

    return current_connection_candidates


def _create_line_connection_candidates_helper(
    item,
    item_id: str,
    line_polygon_extended,
    start_point: Point,
    end_point: Point,
    node_type: GraphNodeType,
    category_distance_threshold: float,
    current_connection_candidates: dict,
) -> dict:
    """Shared logic for line-to-symbol and line-to-text candidate matching."""
    try:
        if item.topX is None or item.topY is None or item.bottomX is None or item.bottomY is None:
            raise ValueError("Item does not have proper bounding box")
    except AttributeError:
        raise ValueError("Item does not have proper bounding box")

    item_polygon = bounding_box_to_polygon(item)

    if not line_polygon_extended.intersects(item_polygon):
        return current_connection_candidates

    start_point_distance = item_polygon.distance(start_point)
    end_point_distance = item_polygon.distance(end_point)

    if start_point_distance <= end_point_distance and \
            (start_point_distance <= category_distance_threshold and
             (current_connection_candidates["start"][CANDIDATE_DISTANCE] is None or
              start_point_distance < current_connection_candidates["start"][CANDIDATE_DISTANCE])):
        current_connection_candidates["start"] = {
            CANDIDATE_NODE: item_id,
            CANDIDATE_TYPE: node_type,
            CANDIDATE_DISTANCE: start_point_distance,
            CANDIDATE_INTERSECTION: False,
        }
    elif end_point_distance < start_point_distance and \
            (end_point_distance <= category_distance_threshold and
             (current_connection_candidates["end"][CANDIDATE_DISTANCE] is None or
              end_point_distance < current_connection_candidates["end"][CANDIDATE_DISTANCE])):
        current_connection_candidates["end"] = {
            CANDIDATE_NODE: item_id,
            CANDIDATE_TYPE: node_type,
            CANDIDATE_DISTANCE: end_point_distance,
            CANDIDATE_INTERSECTION: False,
        }

    return current_connection_candidates


def _create_line_to_line_connection_candidates(
    target_line_item: LineSegment,
    target_extended_line_item: ExtendedLineSegment,
    target_line_id: str,
    source_line_id: str,
    source_line_polygon_extended,
    source_start_point: Point,
    source_end_point: Point,
    current_connection_candidates: dict,
    line_distance_threshold: float,
    graph_line_buffer: float,
) -> dict:
    """Line-to-line candidate matching (point-to-point + T-junction)."""
    if target_line_id == source_line_id:
        return current_connection_candidates

    target_line_polygon = convert_line_to_line_string(target_line_item)
    target_line_polygon_extended = convert_line_to_line_string(target_extended_line_item)
    target_line_polygon_extended = target_line_polygon_extended.buffer(graph_line_buffer)

    if not source_line_polygon_extended.intersects(target_line_polygon_extended):
        return current_connection_candidates

    target_start_point = Point(target_line_item.startX, target_line_item.startY)
    target_end_point = Point(target_line_item.endX, target_line_item.endY)

    start_point_distance = min(
        target_start_point.distance(source_start_point),
        target_end_point.distance(source_start_point),
    )
    end_point_distance = min(
        target_start_point.distance(source_end_point),
        target_end_point.distance(source_end_point),
    )
    start_line_distance = target_line_polygon.distance(source_start_point)
    end_line_distance = target_line_polygon.distance(source_end_point)

    # Case 1: start point closer, non-intersection
    if start_point_distance <= end_point_distance and \
            start_point_distance < line_distance_threshold and \
            _has_update_on_point_distance(current_connection_candidates["start"], start_point_distance):
        current_connection_candidates["start"] = {
            CANDIDATE_NODE: target_line_id,
            CANDIDATE_TYPE: GraphNodeType.line,
            CANDIDATE_DISTANCE: start_point_distance,
            CANDIDATE_INTERSECTION: False,
        }
        return current_connection_candidates
    # Case 2: end point closer, non-intersection
    elif end_point_distance < start_point_distance and \
            end_point_distance < line_distance_threshold and \
            _has_update_on_point_distance(current_connection_candidates["end"], end_point_distance):
        current_connection_candidates["end"] = {
            CANDIDATE_NODE: target_line_id,
            CANDIDATE_TYPE: GraphNodeType.line,
            CANDIDATE_DISTANCE: end_point_distance,
            CANDIDATE_INTERSECTION: False,
        }
        return current_connection_candidates
    # Case 3: T-junction from start
    elif start_line_distance <= end_line_distance and \
            start_line_distance < line_distance_threshold and \
            _has_update_on_line_distance(current_connection_candidates["start"], start_line_distance):
        current_connection_candidates["start"] = {
            CANDIDATE_NODE: target_line_id,
            CANDIDATE_TYPE: GraphNodeType.line,
            CANDIDATE_DISTANCE: start_line_distance,
            CANDIDATE_INTERSECTION: True,
        }
        return current_connection_candidates
    # Case 4: T-junction from end
    elif end_line_distance < start_line_distance and \
            end_line_distance < line_distance_threshold and \
            _has_update_on_line_distance(current_connection_candidates["end"], end_line_distance):
        current_connection_candidates["end"] = {
            CANDIDATE_NODE: target_line_id,
            CANDIDATE_TYPE: GraphNodeType.line,
            CANDIDATE_DISTANCE: end_line_distance,
            CANDIDATE_INTERSECTION: True,
        }
        return current_connection_candidates

    return current_connection_candidates


def _has_update_on_point_distance(connection: dict, point_distance: float) -> bool:
    """Should we update a non-intersection candidate with this distance?"""
    return (
        connection[CANDIDATE_INTERSECTION] is True
        or connection[CANDIDATE_DISTANCE] is None
        or point_distance < connection[CANDIDATE_DISTANCE]
    )


def _has_update_on_line_distance(connection: dict, line_distance: float) -> bool:
    """Should we update a T-junction (intersection) candidate with this distance?"""
    is_intersection = connection[CANDIDATE_INTERSECTION]
    is_symbol_or_text = (
        connection[CANDIDATE_TYPE] is GraphNodeType.symbol
        or connection[CANDIDATE_TYPE] is GraphNodeType.text
    )
    previous_distance = connection[CANDIDATE_DISTANCE]

    return (
        (is_intersection and line_distance < previous_distance)
        or (is_symbol_or_text and line_distance < previous_distance)
        or previous_distance is None
    )
