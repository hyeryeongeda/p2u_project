# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/enums/graph_node_type.py
# License: MIT (Microsoft Corporation)
"""Enum for the graph node types used in the topology graph."""

from enum import Enum


class GraphNodeType(int, Enum):
    """The type of a node in the topology graph."""
    unknown = 0
    line = 1
    symbol = 2
    text = 3  # Not used for creating the graph, just as an intermediate for candidate matching
