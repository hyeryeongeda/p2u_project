# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/enums/arrow_direction.py
# License: MIT (Microsoft Corporation)
"""Enum for the arrow's flow direction along a P&ID line."""

from enum import Enum


class ArrowDirection(str, Enum):
    """The direction of a flow arrow on a P&ID line."""
    unknown = "unknown"
    up = "up"
    left = "left"
    down = "down"
    right = "right"
