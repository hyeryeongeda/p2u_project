# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/utils/normalize_config.py
# License: MIT (Microsoft Corporation)
"""
Helper for converting pixel-space config values into normalized [0,1] units.

The denominator is max(image_width, image_height) so that the same
pixel-space tolerance maps to the same normalized fraction regardless
of which axis dominates the image aspect ratio.
"""


def normalize_pixel_config_value(
    config_in_pixels: int,
    image_width: int,
    image_height: int,
) -> float:
    '''Convert a pixel-space config value into a normalized [0, 1] unit.

    :param config_in_pixels: The config value in pixels.
    :param image_width: The image width in pixels.
    :param image_height: The image height in pixels.
    :return: The normalized config value (config_in_pixels / max(W, H)).
    '''
    return config_in_pixels / max(image_width, image_height)
