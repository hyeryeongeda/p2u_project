"""Synthetic OCR data generator for P&ID tags.

Generates ``(image, ground_truth_text)`` pairs by rendering P&ID-style tag
patterns onto synthetic backgrounds. Used by TrOCRTrainer.

Patterns covered:
  V-101, V-202, ...      (valves)
  FI-301, FI-302, ...    (flow indicator)
  PI-401, ...            (pressure indicator)
  TI-501, ...            (temperature indicator)
  LI-601, ...            (level indicator)
  FC-301, ...            (flow controller)
  L-101-A3, L-202-B5     (line numbers)

Backgrounds: white, grid, noisy. Slight rotation jitter (±5°).
Dependency: PIL only (already in venv).
"""
from __future__ import annotations

import json
import random
import string
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


# ---------------------------------------------------------------------------
# Pattern generators
# ---------------------------------------------------------------------------


def _gen_valve() -> str:
    return f"V-{random.randint(100, 999)}"


def _gen_flow_indicator() -> str:
    return f"FI-{random.randint(100, 999)}"


def _gen_pressure_indicator() -> str:
    return f"PI-{random.randint(100, 999)}"


def _gen_temp_indicator() -> str:
    return f"TI-{random.randint(100, 999)}"


def _gen_level_indicator() -> str:
    return f"LI-{random.randint(100, 999)}"


def _gen_flow_controller() -> str:
    return f"FC-{random.randint(100, 999)}"


def _gen_line_number() -> str:
    letter = random.choice(string.ascii_uppercase)
    return f"L-{random.randint(100, 999)}-{letter}{random.randint(1, 9)}"


PATTERN_GENERATORS = [
    _gen_valve,
    _gen_flow_indicator,
    _gen_pressure_indicator,
    _gen_temp_indicator,
    _gen_level_indicator,
    _gen_flow_controller,
    _gen_line_number,
]


# ---------------------------------------------------------------------------
# Backgrounds
# ---------------------------------------------------------------------------


def _bg_white(size: tuple[int, int]) -> Image.Image:
    return Image.new("RGB", size, color=(255, 255, 255))


def _bg_grid(size: tuple[int, int]) -> Image.Image:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    spacing = random.randint(10, 25)
    alpha = random.randint(220, 240)
    color = (alpha, alpha, alpha)
    for x in range(0, size[0], spacing):
        draw.line([(x, 0), (x, size[1])], fill=color, width=1)
    for y in range(0, size[1], spacing):
        draw.line([(0, y), (size[0], y)], fill=color, width=1)
    return img


def _bg_noisy(size: tuple[int, int]) -> Image.Image:
    import struct
    img = Image.new("RGB", size, color=(255, 255, 255))
    pixels = img.load()
    for y in range(size[1]):
        for x in range(size[0]):
            n = random.randint(220, 255)
            pixels[x, y] = (n, n, n)
    return img.filter(ImageFilter.GaussianBlur(radius=0.3))


BACKGROUND_GENERATORS = [_bg_white, _bg_grid, _bg_noisy]


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------


@dataclass
class SyntheticOCRConfig:
    count: int = 5000
    image_size: tuple[int, int] = (160, 48)
    font_size: int = 28
    font_path: str | None = None  # if None, use PIL default
    rotation_jitter_deg: float = 5.0
    seed: int = 42
    patterns: list[str] = field(default_factory=lambda: [
        "valve", "flow_indicator", "pressure_indicator",
        "temp_indicator", "level_indicator", "flow_controller", "line_number",
    ])


class SyntheticOCRGenerator:
    """Generate (image, text) pairs for OCR training.

    Output layout:
        <output_dir>/
            images/
                sample_00000.png
                sample_00001.png
                ...
            labels.jsonl       # one row per image: {"file": ..., "text": ...}
            manifest.json      # config snapshot + counts
    """

    def __init__(self, config: SyntheticOCRConfig | None = None) -> None:
        self.config = config or SyntheticOCRConfig()
        self._font: ImageFont.ImageFont | None = None

    def _load_font(self) -> ImageFont.ImageFont:
        if self._font is not None:
            return self._font
        if self.config.font_path:
            try:
                self._font = ImageFont.truetype(self.config.font_path, self.config.font_size)
                return self._font
            except (OSError, IOError):
                pass
        # Try common Windows monospace fonts
        for candidate in ("consola.ttf", "cour.ttf", "arial.ttf"):
            try:
                self._font = ImageFont.truetype(candidate, self.config.font_size)
                return self._font
            except (OSError, IOError):
                continue
        # Fallback — bitmap default. Quality is much worse but training won't crash.
        self._font = ImageFont.load_default()
        return self._font

    def _generate_text(self) -> str:
        # Map pattern name → generator
        m = {
            "valve": _gen_valve, "flow_indicator": _gen_flow_indicator,
            "pressure_indicator": _gen_pressure_indicator,
            "temp_indicator": _gen_temp_indicator,
            "level_indicator": _gen_level_indicator,
            "flow_controller": _gen_flow_controller,
            "line_number": _gen_line_number,
        }
        chosen = random.choice([m[p] for p in self.config.patterns if p in m])
        return chosen()

    def _render_one(self) -> tuple[Image.Image, str]:
        text = self._generate_text()
        size = self.config.image_size

        # Choose background
        bg_fn = random.choice(BACKGROUND_GENERATORS)
        img = bg_fn(size)

        # Draw text centered
        draw = ImageDraw.Draw(img)
        font = self._load_font()
        try:
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
        except AttributeError:
            tw, th = draw.textsize(text, font=font)
        tx = (size[0] - tw) // 2
        ty = (size[1] - th) // 2
        draw.text((tx, ty), text, font=font, fill=(0, 0, 0))

        # Optional rotation
        jitter = self.config.rotation_jitter_deg
        if jitter > 0:
            angle = random.uniform(-jitter, jitter)
            img = img.rotate(angle, fillcolor=(255, 255, 255), expand=False)

        return img, text

    def generate(self, count: int | None = None, output_dir: str | Path = "synthetic_ocr") -> dict:
        """Generate ``count`` samples and save them to ``output_dir``.

        Returns the manifest dict (also saved to disk).
        """
        random.seed(self.config.seed)
        n = int(count or self.config.count)

        out = Path(output_dir)
        img_dir = out / "images"
        img_dir.mkdir(parents=True, exist_ok=True)

        labels_path = out / "labels.jsonl"
        with open(labels_path, "w", encoding="utf-8") as f:
            for i in range(n):
                img, text = self._render_one()
                fname = f"sample_{i:05d}.png"
                img.save(img_dir / fname)
                f.write(json.dumps({"file": fname, "text": text}, ensure_ascii=False) + "\n")

        manifest = {
            "count": n,
            "image_size": list(self.config.image_size),
            "patterns": self.config.patterns,
            "seed": self.config.seed,
        }
        with open(out / "manifest.json", "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        return manifest
