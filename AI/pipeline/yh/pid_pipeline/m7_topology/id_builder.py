# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/utils/id_builder_util.py
# License: MIT (Microsoft Corporation)
"""
Node id encoding/decoding utilities for the topology graph.

Node ids follow a 'TYPE-INT' format:
    'l-{int}' for line nodes
    's-{int}' for symbol nodes
    't-{int}' for text nodes (read-only — create_node_id raises for text)

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Algorithmic logic is unchanged.
    - The asymmetric handling of GraphNodeType.text (decoded but not
      encoded) is preserved from the original.
"""

from pid_pipeline.m7_topology.graph_node_type import GraphNodeType


def get_int_id_from_node_id(string_id: str) -> int:
    '''Extract the integer id from a node id string (e.g. "l-42" -> 42).

    :param string_id: The string id (e.g. "l-42").
    :return: The integer id (e.g. 42).
    '''
    return int(string_id.split('-')[-1])


def create_node_id(node_type: GraphNodeType, int_id: int) -> str:
    '''Build a node id string from a GraphNodeType and an integer id.

    Note: GraphNodeType.text is intentionally NOT supported here and will
    raise ValueError. Text node ids exist for read-side decoding only.

    :param node_type: GraphNodeType.line or GraphNodeType.symbol.
    :param int_id: The integer id.
    :return: The encoded node id (e.g. "l-42" or "s-7").
    :raises ValueError: if node_type is not line or symbol.
    '''
    if node_type == GraphNodeType.line:
        return f'l-{int_id}'
    elif node_type == GraphNodeType.symbol:
        return f's-{int_id}'
    else:
        raise ValueError(f'Unknown node type: {node_type}')


def get_node_type_from_node_id(node_id: str) -> GraphNodeType:
    '''Decode a GraphNodeType from a node id string.

    Recognizes 's-', 't-', 'l-' prefixes; everything else returns
    GraphNodeType.unknown.

    :param node_id: The node id string.
    :return: The decoded GraphNodeType.
    '''
    if node_id.split('-')[0] == 's':
        return GraphNodeType.symbol
    elif node_id.split('-')[0] == 't':
        return GraphNodeType.text
    elif node_id.split('-')[0] == 'l':
        return GraphNodeType.line
    else:
        return GraphNodeType.unknown
