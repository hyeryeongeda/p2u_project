# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/connect_symbols_that_are_close.py
# License: MIT (Microsoft Corporation)
"""
Connect symbols that are spatially close on a P&ID image.

The algorithm:
    1. Find all "low-degree" symbols (degree < 2 OR label starts with
       'Equipment/').
    2. For each pair of such symbols whose label prefixes are in the
       allowed set, check if they overlap horizontally OR vertically
       within a padding-extended polygon, and if so, add a connecting
       line node + edge.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Azure-specific `from logger_config import get_logger` replaced with
      standard-library logging.
    - The original `from app.config import config` is replaced with
      module-level constants:
          DEFAULT_SYMBOL_LABEL_PREFIXES_TO_CONNECT_IF_CLOSE
          DEFAULT_GRAPH_SYMBOL_TO_SYMBOL_OVERLAP_REGION_THRESHOLD
      Callers may override these by monkey-patching the module if needed.
    - Pydantic v1 `new_line.dict()` replaced with v2 `new_line.model_dump()`
      (same migration as Day1 Step3 for `BoundingBox.copy() -> model_copy()`).
    - Algorithmic logic is otherwise unchanged.
"""

import logging

from pid_pipeline.core.shapely_utils import (
    bounding_box_to_polygon,
    horizontal_shape_padding,
    is_high_overlap_in_horizontal_region,
    is_high_overlap_in_vertical_region,
    vertical_shape_padding,
)
from pid_pipeline.m6_ocr.symbol_and_text_associated import SymbolAndTextAssociated
from pid_pipeline.m7_topology.create_lines import create_line_between_two_boundingbox
from pid_pipeline.m7_topology.graph_node_type import GraphNodeType
from pid_pipeline.m7_topology.graph_service import GraphService
from pid_pipeline.m7_topology.id_builder import create_node_id

logger = logging.getLogger(__name__)

# Replaces config.symbol_label_prefixes_to_connect_if_close
DEFAULT_SYMBOL_LABEL_PREFIXES_TO_CONNECT_IF_CLOSE: tuple[str, ...] = (
    "Equipment/",
    "Instrument/",
)

# Replaces config.graph_symbol_to_symbol_overlap_region_threshold
DEFAULT_GRAPH_SYMBOL_TO_SYMBOL_OVERLAP_REGION_THRESHOLD: float = 0.5


def connect_symbols_that_are_close(
    graph: GraphService,
    text_and_symbols_associated_list: list[SymbolAndTextAssociated],
    graph_symbol_to_symbol_distance_threshold: float
) -> GraphService:
    """
    Connect symbols that are spatially close.

    Modifies the graph in place by adding line nodes and edges, then
    returns the same GraphService for chaining.

    :param graph: The GraphService to modify.
    :param text_and_symbols_associated_list: All symbols to consider.
    :param graph_symbol_to_symbol_distance_threshold: Max distance for connection.
    :return: The same GraphService (modified in place).
    """
    symbols_with_low_degree = []  # lower than 2

    # Rule 1: Find symbols with low degree
    for symbol in text_and_symbols_associated_list:

        # In terms of process flow, all symbols must be connected to at least two other symbols
        if graph.get_degree(create_node_id(GraphNodeType.symbol, symbol.id)) < 2 or \
           symbol.label.startswith('Equipment/'):
            symbols_with_low_degree.append(symbol)

    logger.info(f'Number of symbols with low degree: {len(symbols_with_low_degree)}')

    # Rule 2: Connect symbols that are horizontally or vertically aligned and close.
    for i, symbol1 in enumerate(symbols_with_low_degree):
        for symbol2 in symbols_with_low_degree[i:]:
            if symbol1.id == symbol2.id:
                continue

            # Filter out symbols that are not in the mapping
            if symbol1.label.startswith(tuple(DEFAULT_SYMBOL_LABEL_PREFIXES_TO_CONNECT_IF_CLOSE)) and \
               symbol2.label.startswith(tuple(DEFAULT_SYMBOL_LABEL_PREFIXES_TO_CONNECT_IF_CLOSE)):
                connect(graph, symbol1, symbol2, graph_symbol_to_symbol_distance_threshold)

    return graph


def connect(graph: GraphService,
            symbol1: SymbolAndTextAssociated,
            symbol2: SymbolAndTextAssociated,
            graph_symbol_to_symbol_distance_threshold: float):
    """Connect two close symbols if they meet the horizontal/vertical overlap criteria."""
    symbol1_polygon = bounding_box_to_polygon(symbol1)
    symbol2_polygon = bounding_box_to_polygon(symbol2)

    if symbol1_polygon.distance(symbol2_polygon) > graph_symbol_to_symbol_distance_threshold:
        return

    did_horizontal_meet_criteria = False
    did_vertical_meet_criteria = False

    symbol1_horizontal_padding_polygon = horizontal_shape_padding(symbol1, graph_symbol_to_symbol_distance_threshold)
    symbol2_horizontal_padding_polygon = horizontal_shape_padding(symbol2, graph_symbol_to_symbol_distance_threshold)
    if symbol1_horizontal_padding_polygon.intersects(symbol2_horizontal_padding_polygon):
        did_horizontal_meet_criteria = is_high_overlap_in_vertical_region(
            symbol1_horizontal_padding_polygon,
            symbol2_horizontal_padding_polygon, DEFAULT_GRAPH_SYMBOL_TO_SYMBOL_OVERLAP_REGION_THRESHOLD)

    symbol1_vertical_padding_polygon = vertical_shape_padding(symbol1, graph_symbol_to_symbol_distance_threshold)
    symbol2_vertical_padding_polygon = vertical_shape_padding(symbol2, graph_symbol_to_symbol_distance_threshold)
    if symbol1_vertical_padding_polygon.intersects(symbol2_vertical_padding_polygon):
        did_vertical_meet_criteria = is_high_overlap_in_horizontal_region(
            symbol1_vertical_padding_polygon,
            symbol2_vertical_padding_polygon, DEFAULT_GRAPH_SYMBOL_TO_SYMBOL_OVERLAP_REGION_THRESHOLD)

    if not did_horizontal_meet_criteria and not did_vertical_meet_criteria:
        return

    symbol1_id = create_node_id(GraphNodeType.symbol, symbol1.id)
    symbol2_id = create_node_id(GraphNodeType.symbol, symbol2.id)

    logger.info(f'Connecting symbol {symbol1_id} with symbol {symbol2_id} because they are close')

    new_line = create_line_between_two_boundingbox(symbol1, symbol2)

    graph.add_node(f'l-{symbol1_id}-{symbol2_id}', node_type=GraphNodeType.line, **new_line.model_dump())
    graph.add_edge(symbol1_id, symbol2_id)
