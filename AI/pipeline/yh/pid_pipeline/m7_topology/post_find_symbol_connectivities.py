# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/post_find_symbol_connectivities.py
# License: MIT (Microsoft Corporation)
"""Build the ConnectedSymbolsItem output list from symbol connection data.

Takes the dict produced by find_symbol_connectivities and, for each asset
symbol, builds a ConnectedSymbolsItem containing that symbol's metadata and
a list of ConnectedSymbolsConnectionItem entries (one per connected symbol).

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Algorithmic logic is unchanged.
    - `BoundingBox(**node)` and `LineSegment(**node)` rely on Pydantic v2's
      default extra='ignore', which silently drops the non-schema keys that
      networkx nodes carry (type, sources, label, etc.).
"""

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m7_topology.connected_symbols_connection_item import (
    ConnectedSymbolsConnectionItem,
)
from pid_pipeline.m7_topology.connected_symbols_item import ConnectedSymbolsItem
from pid_pipeline.m7_topology.flow_direction import FlowDirection
from pid_pipeline.m7_topology.graph_node_type import GraphNodeType
from pid_pipeline.m7_topology.graph_service import GraphService
from pid_pipeline.m7_topology.id_builder import get_int_id_from_node_id
from pid_pipeline.m7_topology.symbol_node_keys import SymbolNodeKeysConfig
from pid_pipeline.m7_topology.traversal_connection import TraversalConnection


def _node_to_bounding_box(node: dict) -> BoundingBox:
    """Convert a networkx node attr dict to a BoundingBox.

    - For symbol nodes: unpacks topX/topY/bottomX/bottomY from the node dict
      (Pydantic v2 extra='ignore' discards the other keys).
    - For line nodes: constructs a LineSegment first, then projects its
      start/end points onto a BoundingBox.
    """
    if node[SymbolNodeKeysConfig.TYPE_KEY] == GraphNodeType.symbol:
        return BoundingBox(**node)
    else:
        line_segment = LineSegment(**node)
        return BoundingBox(
            topX=line_segment.startX,
            topY=line_segment.startY,
            bottomX=line_segment.endX,
            bottomY=line_segment.endY,
        )


def post_find_symbol_connectivities(
    graph_service: GraphService,
    symbol_connections: dict[str, list[TraversalConnection]],
    flow_direction_asset_ids: set[str],
    asset_valve_symbol_ids: set[str],
) -> list[ConnectedSymbolsItem]:
    """Build the list of ConnectedSymbolsItem from symbol connection data.

    :param graph_service: The GraphService holding the node attrs.
    :param symbol_connections: Output of find_symbol_connectivities.
    :param flow_direction_asset_ids: Asset ids whose flow_direction is meaningful.
    :param asset_valve_symbol_ids: Valve ids (also treated as process-flow assets).
    :return: One ConnectedSymbolsItem per asset in symbol_connections.
    """
    process_flow_assets = flow_direction_asset_ids.union(asset_valve_symbol_ids)

    output: list[ConnectedSymbolsItem] = []
    for asset_symbol_id, connected_nodes in symbol_connections.items():
        container_asset_data = graph_service.get_node(asset_symbol_id)
        connected_symbols: list[ConnectedSymbolsConnectionItem] = []

        for traversal_connection in connected_nodes:
            connected_node = traversal_connection.node_id
            visited_ids = traversal_connection.visited_ids

            should_have_flow_direction = (
                asset_symbol_id in process_flow_assets
                and connected_node in process_flow_assets
            )
            flow_direction = (
                traversal_connection.flow_direction
                if should_have_flow_direction
                else FlowDirection.unknown
            )

            segments = [
                _node_to_bounding_box(graph_service.get_node(node_id))
                for node_id in visited_ids
            ]

            asset_data = graph_service.get_node(connected_node)
            connected_symbol = ConnectedSymbolsConnectionItem(
                id=get_int_id_from_node_id(connected_node),
                label=asset_data[SymbolNodeKeysConfig.LABEL_KEY],
                text_associated=asset_data[SymbolNodeKeysConfig.TEXT_ASSOCIATED_KEY],
                segments=segments,
                flow_direction=flow_direction,
                bounding_box=BoundingBox(
                    topX=asset_data[SymbolNodeKeysConfig.TOP_X_KEY],
                    topY=asset_data[SymbolNodeKeysConfig.TOP_Y_KEY],
                    bottomX=asset_data[SymbolNodeKeysConfig.BOTTOM_X_KEY],
                    bottomY=asset_data[SymbolNodeKeysConfig.BOTTOM_Y_KEY],
                ),
            )
            connected_symbols.append(connected_symbol)

        symbol_item = ConnectedSymbolsItem(
            id=get_int_id_from_node_id(asset_symbol_id),
            label=container_asset_data[SymbolNodeKeysConfig.LABEL_KEY],
            text_associated=container_asset_data[SymbolNodeKeysConfig.TEXT_ASSOCIATED_KEY],
            connections=connected_symbols,
            bounding_box=BoundingBox(
                topX=container_asset_data[SymbolNodeKeysConfig.TOP_X_KEY],
                topY=container_asset_data[SymbolNodeKeysConfig.TOP_Y_KEY],
                bottomX=container_asset_data[SymbolNodeKeysConfig.BOTTOM_X_KEY],
                bottomY=container_asset_data[SymbolNodeKeysConfig.BOTTOM_Y_KEY],
            ),
        )
        output.append(symbol_item)

    return output
