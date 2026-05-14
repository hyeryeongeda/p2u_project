# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/enums/flow_direction.py
# License: MIT (Microsoft Corporation)
"""Enum for the flow direction along an edge in the topology graph."""

from enum import Enum


class FlowDirection(str, Enum):
    """The flow direction along a graph edge."""
    unknown = "unknown"
    upstream = "upstream"
    downstream = "downstream"
