# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/bounding_box.py
# License: MIT (Microsoft Corporation)
"""Bounding box model for symbols and text detected on a P&ID image."""

from pydantic import BaseModel


class BoundingBox(BaseModel):
    """
    Axis-aligned bounding box on a P&ID image.

    Coordinates are in image pixel space (or normalized [0,1] depending on
    the producing module). The convention is:
        - topX, topY:    top-left corner
        - bottomX, bottomY: bottom-right corner
    """

    topX: float
    topY: float
    bottomX: float
    bottomY: float
