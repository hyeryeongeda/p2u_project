# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/services/line_detection/utils/line_detection_image_preprocessor.py
# License: MIT (Microsoft Corporation)
"""
Image preprocessor for line detection.

Pipeline (LineDetectionImagePreprocessor.preprocess):
    1. Decode image_bytes into a BGR cv2 image.
    2. Clear symbol bounding boxes (replaced by the most-frequent pixel value).
    3. Clear text bounding boxes (replaced by the most-frequent pixel value).
    4. Convert to grayscale.
    5. Otsu-inverted binarization (dark → 255, bright → 0).

The class also exposes a Zhang-Suen thinning helper for skeletonizing the
binary image before line detection.

Notes on changes from the original:
    - Imports updated to pid_pipeline.* paths.
    - Algorithmic logic is unchanged.
"""

import cv2
import numpy as np

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.core.image_preprocess import to_binary, to_grayscale


class LineDetectionImagePreprocessor:
    """
    Helper class to perform preprocessing on an image for line detection.

    All methods are @staticmethod — the class exists purely as a namespace
    and matches the original Azure structure for direct portability.
    """

    @staticmethod
    def preprocess(
        image_bytes: bytes,
        symbol_bounding_boxes: list[BoundingBox],
        text_bounding_boxes: list[BoundingBox],
    ):
        """
        Preprocess the given image bytes for line detection.

        Applies the following transformations in order:
            1. Decode bytes into a BGR cv2 image.
            2. Clear symbol bounding boxes (replaced by background color).
            3. Clear text bounding boxes (replaced by background color).
            4. Convert to grayscale.
            5. Otsu-inverted binarization (dark → 255).

        :param image_bytes: The image bytes to preprocess.
        :param symbol_bounding_boxes: The symbol bounding boxes to clear.
        :param text_bounding_boxes: The text bounding boxes to clear.
        :return: The preprocessed binary image (single-channel uint8 array).
        """
        # convert image bytes to cv2 image
        image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)

        # Clear symbol bounding boxes
        image = LineDetectionImagePreprocessor.clear_bounding_boxes(image, symbol_bounding_boxes)

        # Clear text bounding boxes
        image = LineDetectionImagePreprocessor.clear_bounding_boxes(image, text_bounding_boxes)

        # Convert to grayscale
        image = to_grayscale(image)

        # Binarization
        image = to_binary(image)

        # return the image
        return image

    @staticmethod
    def clear_bounding_boxes(image, bounding_boxes: list[BoundingBox]):
        """
        Clear the given bounding boxes from the image by filling them with
        the most-frequent pixel value (treated as the background color).

        Note: this method MUTATES the input image in place via cv2.fillPoly,
        and also returns the same array as a convenience.

        :param image: The image to clear the bounding boxes from.
        :param bounding_boxes: The bounding boxes to clear.
        :return: The (in-place) image with the bounding boxes cleared.
        """
        # Compute the histogram of the image
        hist = cv2.calcHist([image], [0], None, [256], [0, 256])

        # Find the index of the most frequent pixel value
        background_value = int(np.argmax(hist))

        for bb in bounding_boxes:
            points = np.array([[bb.bottomX, bb.topY],
                              [bb.bottomX, bb.bottomY],
                              [bb.topX, bb.bottomY],
                              [bb.topX, bb.topY]],
                              np.int32)
            cv2.fillPoly(image, [points], (background_value, background_value, background_value))

        return image

    @staticmethod
    def apply_thinning(image):
        """
        Apply Zhang-Suen thinning (skeletonization) to a binary image.

        Requires opencv-contrib-python (provides cv2.ximgproc).

        :param image: The binary image to thin.
        :return: The thinned (skeletonized) binary image.
        """
        thinningType = cv2.ximgproc.THINNING_ZHANGSUEN
        return cv2.ximgproc.thinning(image, thinningType=thinningType)
