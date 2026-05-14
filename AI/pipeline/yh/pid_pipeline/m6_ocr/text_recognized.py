# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/text_detection/text_recognized.py
# License: MIT (Microsoft Corporation)
"""TextRecognized model — a BoundingBox plus the recognized text string.

This is the first source file in the m6_ocr module. It will be used as
the canonical output type for any future OCR adapter (PaddleOCR, etc.).
"""

from pid_pipeline.core.bounding_box import BoundingBox


class TextRecognized(BoundingBox):
    """
    Represents a piece of text detected on a P&ID image.

    Inherits the four bounding-box coordinates (topX, topY, bottomX, bottomY)
    from BoundingBox and adds:
        - text: the recognized text string
    """
    text: str
