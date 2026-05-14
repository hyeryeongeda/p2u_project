# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/graph_construction/connected_symbols_connection_item.py
# License: MIT (Microsoft Corporation)
"""A single connection target in a ConnectedSymbolsItem's connections list."""

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m7_topology.base_connected_symbols_item import BaseConnectedSymbolsItem
from pid_pipeline.m7_topology.flow_direction import FlowDirection


class ConnectedSymbolsConnectionItem(BaseConnectedSymbolsItem):
    """A symbol that the container symbol is connected to.

    Extends BaseConnectedSymbolsItem with the flow direction along the edge
    and the list of bounding-box segments visited on the way to the connected
    symbol.
    """

    flow_direction: FlowDirection
    segments: list[BoundingBox]
