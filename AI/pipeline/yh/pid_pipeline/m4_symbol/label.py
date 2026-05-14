# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/symbol_detection/label.py
# License: MIT (Microsoft Corporation)
"""Label model for a symbol detected on a P&ID image."""

from __future__ import annotations

from typing import Optional

from pid_pipeline.core.bounding_box import BoundingBox


class Label(BoundingBox):
    """
    A tagged label of a symbol detected on a P&ID image.

    Inherits the four bounding-box coordinates (topX, topY, bottomX, bottomY)
    from BoundingBox and adds detection-specific fields:
        - id:    a unique integer identifier within a single page
        - label: the class name predicted by the detector (e.g. "valve")
        - score: the detector's confidence (Optional, no default — must be
                 explicitly passed, even if as None)
    """

    id: int
    label: str
    score: Optional[float]
