# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/graph_construction/connected_symbols_item.py
# License: MIT (Microsoft Corporation)
"""Top-level output model listing one container symbol and its connections."""

from pid_pipeline.m7_topology.base_connected_symbols_item import BaseConnectedSymbolsItem
from pid_pipeline.m7_topology.connected_symbols_connection_item import (
    ConnectedSymbolsConnectionItem,
)


class ConnectedSymbolsItem(BaseConnectedSymbolsItem):
    """A container symbol along with all the symbols it is connected to."""

    connections: list[ConnectedSymbolsConnectionItem]
