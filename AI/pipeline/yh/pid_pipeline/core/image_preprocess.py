# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/base_image_preprocessor.py
# License: MIT (Microsoft Corporation)
"""
Basic image preprocessing primitives shared across detection modules.

Two pure-function helpers: BGR→grayscale conversion, and Otsu-based
inverted binarization. Both wrap a single OpenCV call.
"""

import cv2


def to_grayscale(image):
    """Convert a 3-channel BGR image to a single-channel grayscale image."""
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def to_binary(image):
    """Otsu-threshold + inverted binarization.

    Pixels darker than the Otsu threshold become 255 (white), brighter
    pixels become 0 (black). This convention is used downstream by line
    detection so that lines (typically dark on a light background) become
    foreground.
    """
    return cv2.threshold(
        image, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
    )[1]
