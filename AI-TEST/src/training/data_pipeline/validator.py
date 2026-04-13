"""Label integrity validator.

Runs before any training to catch broken data early. Reports on:
  - Missing image / label files
  - Empty label files
  - Bounding boxes outside image bounds
  - Tiny boxes (< 5 px) — likely labelling mistakes
  - Huge boxes (> 50% area) — likely labelling mistakes
  - Unknown class IDs (greater than ``nc``)
  - Class distribution (warn on extreme imbalance)
  - Duplicate images (filename collisions, not pixel hashes — that's heavier)

Usage:
    v = LabelValidator(images_dir, labels_dir, num_classes=32)
    report = v.validate()
    print(report.format_summary())
    if report.has_errors():
        sys.exit(1)
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ValidationReport:
    """Structured output of LabelValidator.validate()."""

    # Critical (block training)
    missing_images: list[str] = field(default_factory=list)   # label exists, image missing
    missing_labels: list[str] = field(default_factory=list)   # image exists, label missing
    invalid_bbox: list[tuple[str, int, str]] = field(default_factory=list)  # (file, line_no, reason)
    unknown_classes: list[tuple[str, int, int]] = field(default_factory=list)  # (file, line_no, cls_id)

    # Warnings (allow training)
    empty_labels: list[str] = field(default_factory=list)
    tiny_boxes: list[tuple[str, int]] = field(default_factory=list)        # (file, line_no)
    huge_boxes: list[tuple[str, int]] = field(default_factory=list)
    duplicate_images: list[str] = field(default_factory=list)

    # Stats
    total_images: int = 0
    total_labels: int = 0
    total_annotations: int = 0
    class_distribution: dict[int, int] = field(default_factory=dict)
    num_classes: int = 0

    def has_errors(self) -> bool:
        return bool(
            self.missing_images
            or self.missing_labels
            or self.invalid_bbox
            or self.unknown_classes
        )

    def has_warnings(self) -> bool:
        return bool(
            self.empty_labels
            or self.tiny_boxes
            or self.huge_boxes
            or self.duplicate_images
        )

    def format_summary(self, max_examples: int = 5) -> str:
        """Human-readable summary for CLI output."""
        lines: list[str] = []
        lines.append("=" * 60)
        lines.append("Dataset validation report")
        lines.append("=" * 60)
        lines.append(f"  Images:      {self.total_images}")
        lines.append(f"  Labels:      {self.total_labels}")
        lines.append(f"  Annotations: {self.total_annotations}")
        lines.append(f"  Classes:     {self.num_classes}")
        lines.append("")

        # Errors
        if self.has_errors():
            lines.append("ERRORS (blocking):")
            self._format_section(lines, "missing images", self.missing_images, max_examples)
            self._format_section(lines, "missing labels", self.missing_labels, max_examples)
            self._format_section(lines, "invalid bbox", self.invalid_bbox, max_examples)
            self._format_section(lines, "unknown class IDs", self.unknown_classes, max_examples)
            lines.append("")
        else:
            lines.append("ERRORS:   none")

        # Warnings
        if self.has_warnings():
            lines.append("WARNINGS:")
            self._format_section(lines, "empty labels", self.empty_labels, max_examples)
            self._format_section(lines, "tiny boxes (<5px)", self.tiny_boxes, max_examples)
            self._format_section(lines, "huge boxes (>50% area)", self.huge_boxes, max_examples)
            self._format_section(lines, "duplicate filenames", self.duplicate_images, max_examples)
            lines.append("")
        else:
            lines.append("WARNINGS: none")

        # Class distribution
        if self.class_distribution:
            lines.append("Class distribution:")
            total = sum(self.class_distribution.values()) or 1
            sorted_classes = sorted(self.class_distribution.items())
            max_count = max(self.class_distribution.values())
            for cid, cnt in sorted_classes:
                bar_len = int(20 * cnt / max_count) if max_count else 0
                bar = "#" * bar_len
                pct = 100 * cnt / total
                warn = "  [LOW]" if cnt < 10 else ""
                lines.append(f"  class_{cid:2d}: {cnt:5d} {bar:20s} ({pct:5.1f}%){warn}")

        return "\n".join(lines)

    @staticmethod
    def _format_section(lines: list[str], label: str, items: list, max_examples: int) -> None:
        if not items:
            return
        lines.append(f"  {label}: {len(items)}")
        for ex in items[:max_examples]:
            lines.append(f"    - {ex}")
        if len(items) > max_examples:
            lines.append(f"    ... ({len(items) - max_examples} more)")


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


class LabelValidator:
    """Validate a YOLO-format dataset directory.

    Constructor takes the same paths used by ``data.yaml``:
      images_dir: directory of *.jpg / *.png
      labels_dir: directory of *.txt with normalised cx cy w h
      num_classes: max valid class id + 1 (matches ``nc:`` in data.yaml)

    Set ``min_box_px`` / ``max_box_area_ratio`` thresholds to tune
    sensitivity (defaults follow setup-design-doc).
    """

    def __init__(
        self,
        images_dir: str | Path,
        labels_dir: str | Path,
        num_classes: int,
        min_box_px: int = 5,
        max_box_area_ratio: float = 0.5,
        image_glob: tuple[str, ...] = ("*.jpg", "*.jpeg", "*.png"),
    ) -> None:
        self.images_dir = Path(images_dir)
        self.labels_dir = Path(labels_dir)
        self.num_classes = int(num_classes)
        self.min_box_px = min_box_px
        self.max_box_area_ratio = max_box_area_ratio
        self.image_glob = image_glob

    def validate(self) -> ValidationReport:
        report = ValidationReport(num_classes=self.num_classes)

        if not self.images_dir.exists():
            report.missing_images.append(f"images_dir does not exist: {self.images_dir}")
            return report
        if not self.labels_dir.exists():
            report.missing_labels.append(f"labels_dir does not exist: {self.labels_dir}")
            return report

        # Collect images
        images: list[Path] = []
        for ext in self.image_glob:
            images.extend(self.images_dir.rglob(ext))
        report.total_images = len(images)
        image_stems = {p.stem for p in images}

        # Collect labels
        labels = list(self.labels_dir.rglob("*.txt"))
        report.total_labels = len(labels)
        label_stems = {p.stem for p in labels}

        # Cross-check: images without labels and vice versa
        for img in images:
            if img.stem not in label_stems:
                report.missing_labels.append(img.name)
        for lbl in labels:
            if lbl.stem not in image_stems:
                report.missing_images.append(lbl.name)

        # Duplicate filenames (case-insensitive on Windows)
        stem_counts = Counter(p.stem.lower() for p in images)
        for stem, n in stem_counts.items():
            if n > 1:
                report.duplicate_images.append(f"{stem}.* ×{n}")

        # Per-image dimension lookup (lazy — only when we need it for bbox validation)
        dims_cache: dict[str, tuple[int, int]] = {}

        def _get_dims(stem: str) -> tuple[int, int]:
            if stem in dims_cache:
                return dims_cache[stem]
            for ext in self.image_glob:
                p = self.images_dir / f"{stem}{ext.replace('*', '')}"
                if p.exists():
                    try:
                        from PIL import Image
                        with Image.open(p) as im:
                            dims_cache[stem] = im.size  # (w, h)
                            return im.size
                    except Exception:
                        pass
            dims_cache[stem] = (0, 0)
            return (0, 0)

        # Per-label content checks
        class_counter: Counter[int] = Counter()
        for lbl in labels:
            try:
                with open(lbl, encoding="utf-8") as f:
                    lines = f.readlines()
            except Exception as e:
                report.invalid_bbox.append((lbl.name, 0, f"read failed: {e}"))
                continue

            if not any(line.strip() for line in lines):
                report.empty_labels.append(lbl.name)
                continue

            w, h = _get_dims(lbl.stem)

            for line_no, raw in enumerate(lines, start=1):
                parts = raw.strip().split()
                if not parts:
                    continue
                if len(parts) < 5:
                    report.invalid_bbox.append(
                        (lbl.name, line_no, f"expected 5 fields, got {len(parts)}")
                    )
                    continue

                try:
                    cls_id = int(parts[0])
                    cx, cy, bw, bh = (float(x) for x in parts[1:5])
                except ValueError as e:
                    report.invalid_bbox.append((lbl.name, line_no, f"parse error: {e}"))
                    continue

                # Class id range
                if cls_id < 0 or cls_id >= self.num_classes:
                    report.unknown_classes.append((lbl.name, line_no, cls_id))
                    continue

                class_counter[cls_id] += 1
                report.total_annotations += 1

                # Normalised range
                if not (0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0 and 0.0 < bw <= 1.0 and 0.0 < bh <= 1.0):
                    report.invalid_bbox.append(
                        (lbl.name, line_no, f"out-of-range: cx={cx} cy={cy} bw={bw} bh={bh}")
                    )
                    continue

                # Tiny / huge in absolute pixels (only meaningful if dims known)
                if w > 0 and h > 0:
                    abs_w = bw * w
                    abs_h = bh * h
                    if abs_w < self.min_box_px or abs_h < self.min_box_px:
                        report.tiny_boxes.append((lbl.name, line_no))
                    if (bw * bh) > self.max_box_area_ratio:
                        report.huge_boxes.append((lbl.name, line_no))

        report.class_distribution = dict(class_counter)
        return report
