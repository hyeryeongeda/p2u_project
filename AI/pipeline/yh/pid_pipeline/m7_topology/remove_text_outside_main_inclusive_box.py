# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/graph_construction/remove_text_outside_main_inclusive_box.py
# License: MIT (Microsoft Corporation)
"""
Filter a list of TextRecognized to keep only those entirely within an
inclusive bounding box. Used during graph construction to drop legend/
border noise before building the topology graph.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Algorithmic logic is unchanged.
"""

from typing import Optional

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.core.image_utils import is_data_element_within_bounding_box
from pid_pipeline.m6_ocr.text_recognized import TextRecognized


def remove_text_outside_main_inclusive_box(
        bounding_box_inclusive: Optional[BoundingBox],
        text_list: list[TextRecognized]
        ) -> list[TextRecognized]:
    '''Include items that are within the defined bounding box's coordinates
    (topX, topY, bottomX, and bottomY) to avoid noise for graph construction.

    :param bounding_box_inclusive: BoundingBox normalized coordinates to filter.
        Pass None to disable filtering (returns all items).
    :param text_list: List of items to filter with normalized coordinates.
    :return: Filtered list[TextRecognized] containing only items entirely
             inside bounding_box_inclusive (or all items if it is None).
    '''
    filtered_list = []

    for item in text_list:
        if (is_data_element_within_bounding_box(bounding_box_inclusive, item.topX, item.topY, item.bottomX, item.bottomY)):
            filtered_list.append(item)

    return filtered_list
