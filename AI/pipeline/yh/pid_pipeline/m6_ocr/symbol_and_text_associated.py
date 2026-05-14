# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/text_detection/symbol_and_text_associated.py
# License: MIT (Microsoft Corporation)
"""SymbolAndTextAssociated model — Label plus optional associated text."""

from typing import Optional

from pid_pipeline.m4_symbol.label import Label


class SymbolAndTextAssociated(Label):
    """
    A symbol with optional associated text (e.g. a tag string).

    Inherits from Label (which itself inherits from BoundingBox), so it
    has all of: topX, topY, bottomX, bottomY, id, label, score, plus:
        - text_associated: Optional text label found near the symbol
    """
    text_associated: Optional[str]
