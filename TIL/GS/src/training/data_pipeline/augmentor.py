"""Augmentation pipeline with optional albumentations.

Two execution paths:
  - albumentations available → full P&ID domain augmentations
  - albumentations missing   → PIL/cv2 fallback (basic geometric + photometric)

The augmentor reads its config from ``configs/data/augmentation_default.yaml``
and exposes a single ``apply(image, bboxes)`` method that trainers call
inside their data loader hook.

Trainers that use ultralytics don't need this — ultralytics has its own
augmentation pipeline. This module is for custom trainers (TrOCR, future
Relationformer) and for offline pre-processing.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Any

try:
    import albumentations as A  # type: ignore  # noqa
    _HAS_ALB = True
except ImportError:
    _HAS_ALB = False


class Augmentor:
    """Wraps either an albumentations Compose or a pure-PIL fallback."""

    def __init__(self, config: dict | None = None) -> None:
        self.config = config or {}
        self._build_pipeline()

    @property
    def using_albumentations(self) -> bool:
        return _HAS_ALB and self._alb_pipeline is not None

    def _build_pipeline(self) -> None:
        self._alb_pipeline = None
        if not _HAS_ALB:
            return

        aug_cfg = self.config.get("augmentation", {})
        basic = aug_cfg.get("basic", {})
        domain = aug_cfg.get("domain", {})

        transforms: list[Any] = []

        if basic.get("horizontal_flip"):
            transforms.append(A.HorizontalFlip(p=float(basic["horizontal_flip"])))
        if basic.get("vertical_flip"):
            transforms.append(A.VerticalFlip(p=float(basic["vertical_flip"])))
        if basic.get("rotate_90"):
            transforms.append(A.RandomRotate90(p=float(basic["rotate_90"])))
        if basic.get("brightness_contrast"):
            transforms.append(A.RandomBrightnessContrast(p=float(basic["brightness_contrast"])))
        if basic.get("gaussian_noise"):
            transforms.append(A.GaussNoise(p=float(basic["gaussian_noise"])))

        jpeg = basic.get("jpeg_compression")
        if isinstance(jpeg, dict):
            q = jpeg.get("quality_range", [60, 95])
            transforms.append(A.ImageCompression(
                quality_lower=int(q[0]), quality_upper=int(q[1]),
                p=float(jpeg.get("p", 0.2)),
            ))

        # Domain-specific (where albumentations supports them)
        if domain.get("partial_occlusion"):
            transforms.append(A.CoarseDropout(
                max_holes=2, max_height=24, max_width=24,
                p=float(domain["partial_occlusion"].get("p", 0.1)),
            ))

        if transforms:
            self._alb_pipeline = A.Compose(
                transforms,
                bbox_params=A.BboxParams(format="yolo", label_fields=["class_labels"]),
            )

    def apply(
        self,
        image,  # numpy ndarray HxWxC or PIL Image
        bboxes: list[list[float]] | None = None,
        class_labels: list[int] | None = None,
    ):
        """Apply augmentations to an image and its bounding boxes.

        bboxes: list of [cx, cy, w, h] in YOLO normalised format
        Returns (augmented_image, augmented_bboxes, augmented_labels)
        """
        bboxes = bboxes or []
        class_labels = class_labels or [0] * len(bboxes)

        if self.using_albumentations:
            import numpy as np
            from PIL import Image as PILImage
            if isinstance(image, PILImage.Image):
                image = np.array(image)
            out = self._alb_pipeline(image=image, bboxes=bboxes, class_labels=class_labels)
            return out["image"], out["bboxes"], out["class_labels"]

        # Fallback: PIL-only
        return self._pil_fallback(image, bboxes, class_labels)

    def _pil_fallback(self, image, bboxes, class_labels):
        """Minimal PIL-only augmentation: optional horizontal flip + brightness."""
        from PIL import Image as PILImage, ImageEnhance
        import numpy as np

        if isinstance(image, np.ndarray):
            image = PILImage.fromarray(image)

        aug_cfg = self.config.get("augmentation", {}).get("basic", {})

        # H-flip with probability
        if random.random() < float(aug_cfg.get("horizontal_flip", 0)):
            image = image.transpose(PILImage.FLIP_LEFT_RIGHT)
            bboxes = [[1.0 - cx, cy, w, h] for (cx, cy, w, h) in bboxes]

        # Brightness jitter
        if random.random() < float(aug_cfg.get("brightness_contrast", 0)):
            factor = random.uniform(0.8, 1.2)
            image = ImageEnhance.Brightness(image).enhance(factor)

        return np.array(image), bboxes, class_labels

    @classmethod
    def from_config_file(cls, path: str | Path) -> "Augmentor":
        """Load augmentation config from a yaml file."""
        from runner.io_utils import load_yaml  # type: ignore
        return cls(load_yaml(path))
