# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/graph_construction_service.py
# License: MIT (Microsoft Corporation)
"""End-to-end P&ID graph construction orchestrator.

Takes pre-matched (symbol, text) pairs + line segments and builds a
connected asset graph via the 8-step pipeline:
    extend_lines → filter_text → initialize_graph →
    create_line_connection_candidates → connect_lines →
    connect_symbols → connect_arrows → find_symbol_connectivities (3-stage).

Changes from the original:
    - ``GraphConstructionInferenceRequest`` / ``LineDetectionInferenceResponse``
      wrappers removed — takes decomposed lists directly.
    - ``config.*`` references replaced with function-parameter defaults
      (values taken from Azure ``config.py``).
    - ``draw_graph`` / ``draw_persistent_graph_*`` debug calls removed.
    - ``pid_id``, ``pid_image``, output path parameters removed.
    - ``logger_config`` → ``logging.getLogger``.
    - Pydantic v1 ``.dict()`` → v2 ``.model_dump()``.
    - ``label_map`` parameter added for YOLO flat → Azure hierarchical label
      mapping at graph registration time.
"""

from __future__ import annotations

import logging
from typing import Optional

import networkx as nx

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m6_ocr.symbol_and_text_associated import SymbolAndTextAssociated
from pid_pipeline.m6_ocr.text_recognized import TextRecognized
from pid_pipeline.m7_topology.connect_lines_with_arrows import connect_lines_with_arrows
from pid_pipeline.m7_topology.connect_lines_with_closest_elements import (
    connect_lines_with_closest_elements,
)
from pid_pipeline.m7_topology.connect_symbols_that_are_close import (
    connect_symbols_that_are_close,
)
from pid_pipeline.m7_topology.connected_symbols_item import ConnectedSymbolsItem
from pid_pipeline.m7_topology.create_line_connection_candidates import (
    create_line_connection_candidates,
)
from pid_pipeline.m7_topology.extend_lines import extend_lines
from pid_pipeline.m7_topology.find_symbol_connectivities import (
    find_symbol_connectivities,
)
from pid_pipeline.m7_topology.graph_node_type import GraphNodeType
from pid_pipeline.m7_topology.graph_service import GraphService
from pid_pipeline.m7_topology.id_builder import create_node_id
from pid_pipeline.m7_topology.normalize_config import normalize_pixel_config_value
from pid_pipeline.m7_topology.post_find_symbol_connectivities import (
    post_find_symbol_connectivities,
)
from pid_pipeline.m7_topology.pre_find_symbol_connectivities import (
    pre_find_symbol_connectivities,
)
from pid_pipeline.m7_topology.remove_text_outside_main_inclusive_box import (
    remove_text_outside_main_inclusive_box,
)

logger = logging.getLogger(__name__)


# =====================================================================
# Public API
# =====================================================================

def construct_graph(
    text_and_symbols_associated_list: list[SymbolAndTextAssociated],
    all_text_list: list[TextRecognized],
    line_segments: list[LineSegment],
    image_width: int,
    image_height: int,
    bounding_box_inclusive: Optional[BoundingBox] = None,
    *,
    label_map: Optional[dict[str, str]] = None,
    line_segment_padding_default: float = 0.2,  # Azure config.py (already normalized)
    graph_distance_threshold_for_symbols_pixels: int = 5,  # Azure config.py
    graph_distance_threshold_for_text_pixels: int = 5,  # Azure config.py
    graph_distance_threshold_for_lines_pixels: int = 50,  # Azure config.py
    graph_line_buffer_pixels: int = 5,  # Azure config.py
    graph_symbol_to_symbol_distance_threshold_pixels: int = 10,  # Azure config.py
    propagation_pass_exhaustive_search: bool = False,
    allow_untagged_symbols: bool = False,
) -> tuple[list[ConnectedSymbolsItem], list[dict]]:
    """Orchestrate the full M7 graph construction pipeline.

    :param text_and_symbols_associated_list: Pre-matched symbol+text pairs.
    :param all_text_list: All detected text (unfiltered).
    :param line_segments: Detected line segments (normalized coords).
    :param image_width: Image width in pixels (for threshold normalization).
    :param image_height: Image height in pixels (for threshold normalization).
    :param bounding_box_inclusive: Optional bbox to filter text outside it.
    :param label_map: Optional flat→hierarchical label mapping dict.
    :param line_segment_padding_default: Line extension padding (normalized).
    :param propagation_pass_exhaustive_search: Use exhaustive BFS propagation.
    :return: (connected_symbols, arrow_nodes).
    """
    # Step 0: normalize pixel thresholds to [0, 1]
    norm_sym = normalize_pixel_config_value(
        graph_distance_threshold_for_symbols_pixels, image_width, image_height)
    norm_txt = normalize_pixel_config_value(
        graph_distance_threshold_for_text_pixels, image_width, image_height)
    norm_line = normalize_pixel_config_value(
        graph_distance_threshold_for_lines_pixels, image_width, image_height)
    norm_buf = normalize_pixel_config_value(
        graph_line_buffer_pixels, image_width, image_height)
    norm_sym2sym = normalize_pixel_config_value(
        graph_symbol_to_symbol_distance_threshold_pixels, image_width, image_height)

    # Step 1: extend lines
    extended_lines = extend_lines(line_segments, line_segment_padding_default)

    # Step 2: remove text outside the main inclusive box
    filtered_text = remove_text_outside_main_inclusive_box(
        bounding_box_inclusive, all_text_list)

    # Step 3: initialize graph (register line + symbol nodes)
    graph = _initialize_graph(
        text_and_symbols_associated_list, line_segments, label_map)

    # Step 4: create line connection candidates
    line_connection_candidates = create_line_connection_candidates(
        line_segments,
        extended_lines,
        text_and_symbols_associated_list,
        filtered_text,
        norm_buf,
        norm_sym,
        norm_txt,
        norm_line,
    )

    # Step 5: connect lines with closest elements (uses UNFILTERED text)
    connect_lines_with_closest_elements(
        graph, line_connection_candidates, all_text_list, line_segments)

    # Step 6: connect symbols that are spatially close
    connect_symbols_that_are_close(
        graph, text_and_symbols_associated_list, norm_sym2sym)

    # Step 7: connect lines with arrows
    arrow_nodes = connect_lines_with_arrows(graph, line_segments, extended_lines)

    # Step 8: find symbol connectivities (3-stage)
    pre_result = pre_find_symbol_connectivities(
        graph, allow_untagged_symbols=allow_untagged_symbols)
    symbol_connections = find_symbol_connectivities(
        graph, pre_result, propagation_pass_exhaustive_search)
    asset_connectivities = post_find_symbol_connectivities(
        graph,
        symbol_connections,
        pre_result.flow_direction_asset_ids,
        pre_result.asset_valve_symbol_ids,
    )

    return (asset_connectivities, arrow_nodes)


# =====================================================================
# Private helpers
# =====================================================================

def _initialize_graph(
    text_and_symbols_associated_list: list[SymbolAndTextAssociated],
    line_segments: list[LineSegment],
    label_map: Optional[dict[str, str]] = None,
) -> GraphService:
    """Create a GraphService and register line nodes then symbol nodes.

    Order: lines first (l-0, l-1, ...) then symbols (s-{id}, s-{id}, ...),
    matching the reference implementation.  ``label_map`` is applied to the
    symbol's ``label`` field at registration time without mutating the input.
    """
    graph = GraphService(nx.Graph())

    # Register line nodes
    for idx, line_segment in enumerate(line_segments):
        node_data = line_segment.model_dump()
        node_data["node_type"] = GraphNodeType.line
        node_id = create_node_id(GraphNodeType.line, idx)
        graph.add_node(node_id, **node_data)

    # Register symbol nodes
    for symbol in text_and_symbols_associated_list:
        node_data = symbol.model_dump()
        node_data["node_type"] = GraphNodeType.symbol
        if label_map and symbol.label in label_map:
            node_data["label"] = label_map[symbol.label]
        # Downstream post_find builds Pydantic ConnectedSymbolsItem whose
        # text_associated field is typed `str` (not Optional). Coerce any
        # None here so that untagged-symbol flows (SSAFY) don't break the
        # validation, while Azure-tagged data is unaffected.
        if node_data.get("text_associated") is None:
            node_data["text_associated"] = ""
        node_id = create_node_id(GraphNodeType.symbol, symbol.id)
        graph.add_node(node_id, **node_data)

    return graph
