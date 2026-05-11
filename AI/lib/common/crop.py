"""Crop with padding — 분류 / VLM 단계 공용."""
from __future__ import annotations

from PIL import Image


def crop_with_padding(img: Image.Image, bbox, pad_ratio: float = 0.1) -> Image.Image:
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    pw, ph = w * pad_ratio, h * pad_ratio
    return img.crop((
        max(0, int(x1 - pw)),
        max(0, int(y1 - ph)),
        min(img.size[0], int(x2 + pw)),
        min(img.size[1], int(y2 + ph)),
    ))
