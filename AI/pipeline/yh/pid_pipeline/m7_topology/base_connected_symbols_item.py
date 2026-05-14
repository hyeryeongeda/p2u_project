# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/graph_construction/base_connected_symbols_item.py
# License: MIT (Microsoft Corporation)
"""Base model for connected-symbols items in the topology output."""

from pydantic import BaseModel

from pid_pipeline.core.bounding_box import BoundingBox


class BaseConnectedSymbolsItem(BaseModel):
    """Base class for symbols that participate in connectivity output.

    All connected-symbols items (both the top-level symbol and each of its
    connections) share this core: an integer id, its predicted label, the
    text associated with it, and its bounding box on the image.
    """

    id: int
    label: str
    text_associated: str
    bounding_box: BoundingBox
