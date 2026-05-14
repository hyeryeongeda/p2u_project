# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/graph_construction/traversal_connection.py
# License: MIT (Microsoft Corporation)
"""TraversalConnection model used during graph BFS traversal."""

from pydantic import BaseModel

from pid_pipeline.m7_topology.flow_direction import FlowDirection


class TraversalConnection(BaseModel):
    """A connection in the graph encountered during traversal.

    - node_id: the id of the node we are connected to
    - flow_direction: the flow direction inferred during BFS
    - visited_ids: the ordered list of node ids visited along the path
      to reach this connection (used to propagate flow direction back
      after the traversal completes)
    """
    node_id: str = str()
    flow_direction: FlowDirection = FlowDirection.unknown
    visited_ids: list[str] = []
