# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/graph_service.py
# License: MIT (Microsoft Corporation)
"""
GraphService — networkx wrapper for the P&ID topology graph.

This module ports the GraphService class from the Azure reference. It
exposes 12 methods that build, query, and traverse a networkx Graph of
symbol/line/text nodes.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Azure-specific `from logger_config import get_logger` replaced with
      standard-library logging.
    - The original `from app.config import config` is replaced with a
      module-level constant DEFAULT_ARROW_SYMBOL_LABEL. Callers can
      override this by passing arrow_symbol_label= explicitly.
    - Algorithmic logic of all methods is unchanged.
"""

from __future__ import annotations

import logging
from typing import Union

import cv2
import networkx as nx
import numpy as np

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.core.draw_elements import draw_annotation_on_image, draw_line
from pid_pipeline.core.image_details import ImageDetails
from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m7_topology.flow_direction import FlowDirection
from pid_pipeline.m7_topology.graph_node_type import GraphNodeType
from pid_pipeline.m7_topology.symbol_node_keys import SymbolNodeKeysConfig
from pid_pipeline.m7_topology.traversal_connection import TraversalConnection

logger = logging.getLogger(__name__)

# Replaces `from app.config import config; config.arrow_symbol_label`.
# Callers may override by passing `arrow_symbol_label=` explicitly.
DEFAULT_ARROW_SYMBOL_LABEL: str = "arrow"


class GraphService:
    def __init__(self, G: nx.Graph):
        self.G = G

    def add_node(self, node_id: str, node_type: GraphNodeType, **kwargs):
        """Add a node to the graph.

        :param node_id: The id of the node.
        :param node_type: The type of the node.
        :param kwargs: Additional properties of the node.
        """
        if node_type == GraphNodeType.symbol and SymbolNodeKeysConfig.LABEL_KEY not in kwargs:
            raise Exception('Symbol nodes must have a label')

        # deleting the type key from the kwargs to not add duplicate type to node
        # duplicate type attribute will cause an error
        if SymbolNodeKeysConfig.TYPE_KEY in kwargs:
            del kwargs[SymbolNodeKeysConfig.TYPE_KEY]

        kwargs[SymbolNodeKeysConfig.SOURCES_KEY] = set()

        self.G.add_node(node_id, type=node_type, **kwargs)

    def add_edge(self, node_id_1: str, node_id_2: str, **kwargs):
        """Add an edge between two nodes."""
        self.G.add_edge(node_id_1, node_id_2, **kwargs)

    def get_node(self, node_id: str):
        """Return the node attribute dict for node_id."""
        return self.G.nodes[node_id]

    def get_degree(self, node_id: str):
        """Return the degree (number of neighbors) of node_id."""
        return self.G.degree[node_id]

    def get_symbol_nodes(self):
        """Return a list of (node_id, node_attrs) for all symbol nodes."""
        nodes = []
        for node_id, node in self.G.nodes(data=True):
            if node[SymbolNodeKeysConfig.TYPE_KEY] == GraphNodeType.symbol:
                nodes.append((node_id, node))
        return nodes

    def get_arrow_symbols_at_T_junction(
        self,
        arrow_symbol_label: str = DEFAULT_ARROW_SYMBOL_LABEL,
    ):
        """Return arrow-symbol nodes at T-junctions (degree > 2 with > 2 line neighbors)."""
        degree_criteria = 2
        nodes = self.G.nodes(data=True)

        # getting the arrows with a degree higher than the criteria
        arrow_symbols = [
            node_id for node_id, node in nodes if (
                node[SymbolNodeKeysConfig.TYPE_KEY] == GraphNodeType.symbol and
                SymbolNodeKeysConfig.LABEL_KEY in node and
                node[SymbolNodeKeysConfig.LABEL_KEY] == arrow_symbol_label and
                self.get_degree(node_id) > degree_criteria
            )
        ]

        # checking the neighbors of the arrow symbols to see if they are lines
        high_degree_arrow_symbols = []
        for arrow_symbol in arrow_symbols:
            neighbors = self.get_neighbors(arrow_symbol)
            line_count = 0
            for neighbor in neighbors:
                neighbor_node = self.get_node(neighbor)
                if neighbor_node[SymbolNodeKeysConfig.TYPE_KEY] == GraphNodeType.line:
                    line_count += 1
            if line_count > degree_criteria:
                high_degree_arrow_symbols.append(arrow_symbol)
        return high_degree_arrow_symbols

    def publish_sources(self, temp_sources_key: str):
        """Move temp_sources_key to the canonical SOURCES_KEY on each node.

        Untraceable nodes (those whose temp source forms a closed loop)
        have their temp_sources_key removed instead of published.
        """
        untraceable_node_ids = self._get_untraceable_node_ids(temp_sources_key)
        for untraceable_node_id in untraceable_node_ids:
            node = self.get_node(untraceable_node_id)
            if temp_sources_key in node:
                del node[temp_sources_key]

        nodes = self.G.nodes(data=True)
        for _, node in nodes:
            if temp_sources_key in node:
                node[SymbolNodeKeysConfig.SOURCES_KEY] = node[temp_sources_key]
                del node[temp_sources_key]

    def get_symbol_nodes_by_key(self, key: str, value: str):
        """Return symbol nodes whose attribute `key` equals `value`."""
        nodes = []
        for node_id, node in self.G.nodes(data=True):
            if node[SymbolNodeKeysConfig.TYPE_KEY] == GraphNodeType.symbol and node[key] == value:
                nodes.append((node_id, node))
        return nodes

    def get_neighbors(self, node_id: str):
        """Return the list of neighbor node ids of node_id."""
        return list(self.G.neighbors(node_id))

    def get_connected_nodes(
        self,
        starting_node: str,
        asset_symbol_ids: set[str],
        exhaust_paths: bool = False,
        propagation_pass: bool = False,
        junction_arrow_ids: Union[set[str], None] = None,
        arrow_symbol_label: str = DEFAULT_ARROW_SYMBOL_LABEL,
    ) -> list[TraversalConnection]:
        """Traverse the graph from `starting_node` until asset symbols are reached.

        :param starting_node: The id of the starting node.
        :param asset_symbol_ids: The ids of the asset symbols to reach.
        :param exhaust_paths: Whether to exhaust all paths or not.
        :param propagation_pass: Whether this is a propagation pass or not.
        :param junction_arrow_ids: The ids of the junction arrows. Only used
            in the propagation pass.
        :param arrow_symbol_label: The label of the arrow symbol.
        :return: The list of connected objects with flow direction.
        """
        queue = []
        queue.append(TraversalConnection(node_id=starting_node, flow_direction=FlowDirection.unknown))
        visited = {starting_node}
        connected_objects = []

        while queue:
            traversal_connection = queue.pop(0)
            s = traversal_connection.node_id
            flow_direction = traversal_connection.flow_direction
            current_visited_ids = traversal_connection.visited_ids

            neighbors = list(self.G.neighbors(s))
            for neighbor in neighbors:
                if (exhaust_paths and neighbor in current_visited_ids) or \
                        (not exhaust_paths and neighbor in visited) or \
                        neighbor == starting_node:
                    continue

                visited.add(neighbor)

                new_visited_ids = current_visited_ids.copy()
                new_flow_direction = flow_direction
                node = self.G.nodes[neighbor]

                last_node = self.G.nodes[s]
                # checking if flow direction is moving in the wrong direction (upstream)
                if SymbolNodeKeysConfig.SOURCES_KEY in last_node and \
                        neighbor in last_node[SymbolNodeKeysConfig.SOURCES_KEY]:
                    continue

                # checking if flow direction is moving in the right direction (downstream)
                if SymbolNodeKeysConfig.SOURCES_KEY in node and s in node[SymbolNodeKeysConfig.SOURCES_KEY]:
                    new_flow_direction = FlowDirection.downstream
                    if propagation_pass and SymbolNodeKeysConfig.LABEL_KEY in node and \
                            node[SymbolNodeKeysConfig.LABEL_KEY] == arrow_symbol_label and \
                            neighbor in junction_arrow_ids:
                        connected_objects.append(
                            TraversalConnection(node_id=neighbor, flow_direction=new_flow_direction, visited_ids=new_visited_ids)
                        )
                        continue

                # if the neighbor is an asset symbol, add it to the connected objects
                if node[SymbolNodeKeysConfig.TYPE_KEY] == GraphNodeType.symbol and neighbor in asset_symbol_ids:
                    connected_objects.append(
                        TraversalConnection(node_id=neighbor, flow_direction=new_flow_direction, visited_ids=new_visited_ids)
                    )
                    continue

                new_visited_ids.append(neighbor)
                queue.append(TraversalConnection(node_id=neighbor, flow_direction=new_flow_direction, visited_ids=new_visited_ids))

        return connected_objects

    def propagate_flow_direction(
        self,
        symbol_node_id: str,
        traversal_connections: list[TraversalConnection],
        key: str,
    ):
        """Propagate the flow direction back along visited paths.

        For each connected node found by get_connected_nodes, this writes
        a per-key source set on each visited node so that follow-up
        traversals can detect already-flowed-through nodes.
        """
        for connected_node in traversal_connections:
            # init the key for all the seen nodes
            for visited in connected_node.visited_ids:
                node = self.get_node(visited)
                if key not in node:
                    node[key] = node[SymbolNodeKeysConfig.SOURCES_KEY].copy()

            node = self.get_node(connected_node.node_id)
            if key not in node:
                node[key] = node[SymbolNodeKeysConfig.SOURCES_KEY].copy()

            # check if the flow direction is unknown
            if connected_node.flow_direction == FlowDirection.unknown.value:
                continue

            last = symbol_node_id
            for visited in connected_node.visited_ids:
                node = self.get_node(visited)
                node[key].add(last)
                last = visited

            node = self.get_node(connected_node.node_id)
            node[key].add(last)

    def _get_untraceable_node_ids(self, source_key: str):
        """Return ids of nodes whose source_key forms a self-blocking loop."""
        node_ids: list[str] = []
        for node_id, node in self.G.nodes(data=True):
            blocking = True
            sources = node.get(source_key, set())

            # we could check the following:
            # if not sources or len(sources) < 2:
            #     continue
            # The reason not to is because a node of degree 1 can have the wrong assignment to make the node untraceable
            # so in this case, we still perform the check below

            for source in sources:
                source_node = self.get_node(source)
                if source_key not in source_node:  # not blocking since the node is not in the source
                    blocking = False
                    break
                if node_id not in source_node[source_key]:  # not blocking since the node is not in the source
                    blocking = False
                    break
            if blocking:
                node_ids.append(node_id)

        return node_ids

    def draw_graph(self, image_details: ImageDetails, pid_image: bytes, file_path: str):
        """
        Draw the topology graph on top of the P&ID image and save it to file_path.

        Symbol nodes are rendered as labeled bounding boxes via
        draw_annotation_on_image; line nodes are rendered as line segments
        via draw_line. The output is written to disk via cv2.imwrite.
        """
        img = cv2.imdecode(np.frombuffer(pid_image, np.uint8), cv2.IMREAD_COLOR)

        for node in self.G.nodes(data=True):
            node_info = node[1]
            node_type = node_info['type']

            color = (0, 155, 0)

            if node_type == GraphNodeType.symbol:
                draw_annotation_on_image(node_info['id'],
                                         img,
                                         image_details,
                                         BoundingBox(
                                              topX=node_info['topX'],
                                              bottomX=node_info['bottomX'],
                                              topY=node_info['topY'],
                                              bottomY=node_info['bottomY'],
                                         ),
                                         node_info['text_associated'],
                                         None,
                                         color,
                                         color)
            else:
                draw_line(
                    img,
                    image_details,
                    LineSegment(
                        startX=node_info['startX'],
                        endX=node_info['endX'],
                        startY=node_info['startY'],
                        endY=node_info['endY']),
                    color)

        cv2.imwrite(file_path, img)
