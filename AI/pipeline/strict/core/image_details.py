# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/models/image_details.py
# License: MIT (Microsoft Corporation)
"""ImageDetails model carrying format/width/height for a P&ID image."""

from pydantic import BaseModel


class ImageDetails(BaseModel):
    """
    Represents the details of a P&ID image.

    - format: image format string (default 'png')
    - width:  image width in pixels (required)
    - height: image height in pixels (required)
    """
    format: str = 'png'
    width: int
    height: int
