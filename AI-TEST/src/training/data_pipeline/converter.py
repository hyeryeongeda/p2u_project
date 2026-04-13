"""Format converter — COCO ↔ YOLO ↔ VOC ↔ LabelMe.

Strategy: COCO is the canonical intermediate format. Any input format is
first parsed into a COCO dict, then any output format is generated from
that dict. This makes adding a new format O(2) instead of O(n²).

Usage:
    conv = FormatConverter()
    conv.convert(
        source_dir="path/to/labelme",
        source_fmt="labelme",
        target_dir="path/to/output_yolo",
        target_fmt="yolo",
        class_map={"valve": 0, "pump": 1, ...},
    )

All paths use ``Path``. JSON I/O is always UTF-8 (Korean-safe).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


SUPPORTED_FORMATS = ("coco", "yolo", "voc", "labelme")


@dataclass
class CocoImage:
    id: int
    file_name: str
    width: int
    height: int


@dataclass
class CocoAnnotation:
    id: int
    image_id: int
    category_id: int
    bbox: list[float]  # [x, y, w, h] in absolute pixels (COCO format)
    area: float = 0.0
    iscrowd: int = 0


@dataclass
class CocoCategory:
    id: int
    name: str
    supercategory: str = ""


@dataclass
class CocoDataset:
    """In-memory COCO representation that all conversions go through."""
    images: list[CocoImage] = field(default_factory=list)
    annotations: list[CocoAnnotation] = field(default_factory=list)
    categories: list[CocoCategory] = field(default_factory=list)

    @property
    def class_names(self) -> list[str]:
        return [c.name for c in sorted(self.categories, key=lambda c: c.id)]

    def to_dict(self) -> dict:
        return {
            "images": [
                {"id": i.id, "file_name": i.file_name, "width": i.width, "height": i.height}
                for i in self.images
            ],
            "annotations": [
                {
                    "id": a.id, "image_id": a.image_id, "category_id": a.category_id,
                    "bbox": a.bbox, "area": a.area, "iscrowd": a.iscrowd,
                }
                for a in self.annotations
            ],
            "categories": [
                {"id": c.id, "name": c.name, "supercategory": c.supercategory}
                for c in self.categories
            ],
        }


# ---------------------------------------------------------------------------
# Format converter
# ---------------------------------------------------------------------------


class FormatConverter:
    """COCO ↔ YOLO ↔ VOC ↔ LabelMe.

    Coverage matrix (1.0):
      yolo    → coco   ✓
      coco    → yolo   ✓
      coco    → coco   ✓ (passthrough)
      voc     → coco   ✓
      labelme → coco   ✓
      coco    → voc      [NotImplemented — added on demand]
      coco    → labelme  [NotImplemented — added on demand]

    For most P&ID work the user gets data in YOLO, COCO, or LabelMe and we
    need to feed it into ultralytics (YOLO), so the missing branches above
    are not on the critical path.
    """

    def convert(
        self,
        source_dir: str | Path,
        source_fmt: str,
        target_dir: str | Path,
        target_fmt: str,
        class_map: dict[str, int] | None = None,
        image_glob: str = "*.jpg",
    ) -> CocoDataset:
        """Convert ``source_dir`` (in ``source_fmt``) to ``target_dir`` (in ``target_fmt``).

        Returns the canonical COCO representation for inspection.
        """
        source_dir = Path(source_dir)
        target_dir = Path(target_dir)

        if source_fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported source format: {source_fmt}. {SUPPORTED_FORMATS}")
        if target_fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported target format: {target_fmt}. {SUPPORTED_FORMATS}")
        if not source_dir.exists():
            raise FileNotFoundError(f"Source not found: {source_dir}")

        # Step 1: source → COCO
        if source_fmt == "coco":
            coco = self._load_coco(source_dir)
        elif source_fmt == "yolo":
            coco = self._yolo_to_coco(source_dir, class_map=class_map, image_glob=image_glob)
        elif source_fmt == "voc":
            coco = self._voc_to_coco(source_dir)
        elif source_fmt == "labelme":
            coco = self._labelme_to_coco(source_dir, class_map=class_map)
        else:
            raise NotImplementedError(source_fmt)

        # Step 2: COCO → target
        target_dir.mkdir(parents=True, exist_ok=True)
        if target_fmt == "coco":
            self._save_coco(coco, target_dir)
        elif target_fmt == "yolo":
            self._coco_to_yolo(coco, target_dir, source_dir, image_glob)
        elif target_fmt in ("voc", "labelme"):
            raise NotImplementedError(
                f"COCO → {target_fmt} not implemented yet. "
                f"YOLO and COCO output cover the current trainers."
            )

        return coco

    # -- loaders -------------------------------------------------------------

    def _load_coco(self, source_dir: Path) -> CocoDataset:
        """Load a single COCO JSON. Searches for ``*.json`` if directory."""
        if source_dir.is_file():
            json_path = source_dir
        else:
            candidates = list(source_dir.glob("*.json"))
            if not candidates:
                raise FileNotFoundError(f"No COCO JSON in {source_dir}")
            json_path = candidates[0]

        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)

        coco = CocoDataset()
        for img in data.get("images", []):
            coco.images.append(CocoImage(
                id=img["id"], file_name=img["file_name"],
                width=img.get("width", 0), height=img.get("height", 0),
            ))
        for ann in data.get("annotations", []):
            coco.annotations.append(CocoAnnotation(
                id=ann["id"], image_id=ann["image_id"],
                category_id=ann["category_id"], bbox=list(ann["bbox"]),
                area=float(ann.get("area", 0)), iscrowd=int(ann.get("iscrowd", 0)),
            ))
        for cat in data.get("categories", []):
            coco.categories.append(CocoCategory(
                id=cat["id"], name=cat["name"],
                supercategory=cat.get("supercategory", ""),
            ))
        return coco

    def _yolo_to_coco(
        self,
        source_dir: Path,
        class_map: dict[str, int] | None = None,
        image_glob: str = "*.jpg",
    ) -> CocoDataset:
        """YOLO format: ``images/<name>.jpg`` + ``labels/<name>.txt`` (cls cx cy w h normalized).

        ``source_dir`` must contain BOTH ``images/`` and ``labels/`` subdirs,
        OR the directory itself contains both image and txt files (flat layout).
        """
        # Detect layout
        if (source_dir / "images").exists() and (source_dir / "labels").exists():
            img_dir = source_dir / "images"
            lbl_dir = source_dir / "labels"
        else:
            img_dir = source_dir
            lbl_dir = source_dir

        # Try common image extensions if glob fails
        image_paths: list[Path] = []
        for ext in (image_glob, "*.jpg", "*.jpeg", "*.png"):
            image_paths = sorted(img_dir.rglob(ext))
            if image_paths:
                break
        if not image_paths:
            raise FileNotFoundError(f"No images found in {img_dir}")

        coco = CocoDataset()
        ann_id = 1
        max_class_id = -1

        for img_id, img_path in enumerate(image_paths, start=1):
            # Get image dimensions
            try:
                from PIL import Image
                with Image.open(img_path) as im:
                    w, h = im.size
            except Exception:
                w, h = 0, 0

            coco.images.append(CocoImage(
                id=img_id, file_name=img_path.name, width=w, height=h,
            ))

            # Find matching label file
            label_path = lbl_dir / f"{img_path.stem}.txt"
            if not label_path.exists():
                # Try same dir as image
                label_path = img_path.parent / f"{img_path.stem}.txt"
            if not label_path.exists():
                continue

            with open(label_path, encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split()
                    if len(parts) < 5:
                        continue
                    cls_id = int(parts[0])
                    cx, cy, bw, bh = map(float, parts[1:5])
                    max_class_id = max(max_class_id, cls_id)

                    # Normalized → absolute pixels
                    abs_w = bw * w
                    abs_h = bh * h
                    abs_x = (cx - bw / 2) * w
                    abs_y = (cy - bh / 2) * h

                    coco.annotations.append(CocoAnnotation(
                        id=ann_id, image_id=img_id, category_id=cls_id,
                        bbox=[abs_x, abs_y, abs_w, abs_h], area=abs_w * abs_h,
                    ))
                    ann_id += 1

        # Build categories
        if class_map:
            for name, cid in class_map.items():
                coco.categories.append(CocoCategory(id=cid, name=name))
        else:
            for i in range(max_class_id + 1):
                coco.categories.append(CocoCategory(id=i, name=f"class_{i}"))

        return coco

    def _voc_to_coco(self, source_dir: Path) -> CocoDataset:
        """Pascal VOC XML annotations → COCO."""
        import xml.etree.ElementTree as ET

        xml_files = sorted(source_dir.rglob("*.xml"))
        if not xml_files:
            raise FileNotFoundError(f"No VOC XML in {source_dir}")

        coco = CocoDataset()
        ann_id = 1
        cat_name_to_id: dict[str, int] = {}

        for img_id, xml_path in enumerate(xml_files, start=1):
            tree = ET.parse(xml_path)
            root = tree.getroot()
            file_name = root.findtext("filename") or f"{xml_path.stem}.jpg"
            size = root.find("size")
            w = int(size.findtext("width") or 0) if size is not None else 0
            h = int(size.findtext("height") or 0) if size is not None else 0

            coco.images.append(CocoImage(
                id=img_id, file_name=file_name, width=w, height=h,
            ))

            for obj in root.findall("object"):
                name = obj.findtext("name") or "unknown"
                if name not in cat_name_to_id:
                    cat_name_to_id[name] = len(cat_name_to_id)
                cat_id = cat_name_to_id[name]

                bbox = obj.find("bndbox")
                if bbox is None:
                    continue
                xmin = float(bbox.findtext("xmin") or 0)
                ymin = float(bbox.findtext("ymin") or 0)
                xmax = float(bbox.findtext("xmax") or 0)
                ymax = float(bbox.findtext("ymax") or 0)
                bw, bh = xmax - xmin, ymax - ymin

                coco.annotations.append(CocoAnnotation(
                    id=ann_id, image_id=img_id, category_id=cat_id,
                    bbox=[xmin, ymin, bw, bh], area=bw * bh,
                ))
                ann_id += 1

        for name, cid in sorted(cat_name_to_id.items(), key=lambda kv: kv[1]):
            coco.categories.append(CocoCategory(id=cid, name=name))
        return coco

    def _labelme_to_coco(
        self,
        source_dir: Path,
        class_map: dict[str, int] | None = None,
    ) -> CocoDataset:
        """LabelMe JSON files (one per image) → COCO."""
        json_files = sorted(source_dir.rglob("*.json"))
        if not json_files:
            raise FileNotFoundError(f"No LabelMe JSON in {source_dir}")

        coco = CocoDataset()
        ann_id = 1
        cat_name_to_id: dict[str, int] = dict(class_map) if class_map else {}

        for img_id, json_path in enumerate(json_files, start=1):
            with open(json_path, encoding="utf-8") as f:
                data = json.load(f)

            file_name = data.get("imagePath") or f"{json_path.stem}.jpg"
            w = int(data.get("imageWidth", 0))
            h = int(data.get("imageHeight", 0))

            coco.images.append(CocoImage(
                id=img_id, file_name=file_name, width=w, height=h,
            ))

            for shape in data.get("shapes", []):
                label = shape.get("label", "unknown")
                if label not in cat_name_to_id:
                    cat_name_to_id[label] = len(cat_name_to_id)
                cat_id = cat_name_to_id[label]

                points = shape.get("points", [])
                if len(points) < 2:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                xmin, ymin = min(xs), min(ys)
                xmax, ymax = max(xs), max(ys)
                bw, bh = xmax - xmin, ymax - ymin

                coco.annotations.append(CocoAnnotation(
                    id=ann_id, image_id=img_id, category_id=cat_id,
                    bbox=[xmin, ymin, bw, bh], area=bw * bh,
                ))
                ann_id += 1

        for name, cid in sorted(cat_name_to_id.items(), key=lambda kv: kv[1]):
            if not any(c.id == cid for c in coco.categories):
                coco.categories.append(CocoCategory(id=cid, name=name))
        return coco

    # -- savers --------------------------------------------------------------

    def _save_coco(self, coco: CocoDataset, target_dir: Path) -> None:
        target_dir.mkdir(parents=True, exist_ok=True)
        out_path = target_dir / "annotations.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(coco.to_dict(), f, ensure_ascii=False, indent=2)

    def _coco_to_yolo(
        self,
        coco: CocoDataset,
        target_dir: Path,
        source_dir: Path,
        image_glob: str = "*.jpg",
    ) -> None:
        """Write YOLO ``labels/<name>.txt`` (normalized) and a ``data.yaml`` stub.

        Does NOT copy/link images — assumes ``source_dir`` already has them
        and the user will set ``data.yaml::path`` accordingly.
        """
        labels_dir = target_dir / "labels"
        labels_dir.mkdir(parents=True, exist_ok=True)

        # Group annotations by image
        anns_by_image: dict[int, list[CocoAnnotation]] = {}
        for ann in coco.annotations:
            anns_by_image.setdefault(ann.image_id, []).append(ann)

        # Build {image_id: image_dims}
        image_by_id = {img.id: img for img in coco.images}

        for img_id, anns in anns_by_image.items():
            img = image_by_id.get(img_id)
            if img is None or img.width == 0 or img.height == 0:
                continue
            label_lines: list[str] = []
            for a in anns:
                x, y, w, h = a.bbox
                cx = (x + w / 2) / img.width
                cy = (y + h / 2) / img.height
                nw = w / img.width
                nh = h / img.height
                # Clamp to [0,1] in case of slight overflow
                cx, cy = max(0.0, min(1.0, cx)), max(0.0, min(1.0, cy))
                nw, nh = max(0.0, min(1.0, nw)), max(0.0, min(1.0, nh))
                label_lines.append(
                    f"{a.category_id} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}"
                )
            stem = Path(img.file_name).stem
            with open(labels_dir / f"{stem}.txt", "w", encoding="utf-8") as f:
                f.write("\n".join(label_lines) + ("\n" if label_lines else ""))

        # Write a data.yaml stub
        nc = max((c.id for c in coco.categories), default=-1) + 1
        names_dict = {c.id: c.name for c in coco.categories}
        # Fill gaps so YAML doesn't have missing keys
        for i in range(nc):
            names_dict.setdefault(i, f"class_{i}")

        yaml_lines = [
            "# Auto-generated by FormatConverter._coco_to_yolo",
            f"path: {source_dir.resolve().as_posix()}",
            "train: images/train",
            "val: images/val",
            "",
            f"nc: {nc}",
            "names:",
        ]
        for i in range(nc):
            yaml_lines.append(f"  {i}: {names_dict[i]}")
        with open(target_dir / "data.yaml", "w", encoding="utf-8") as f:
            f.write("\n".join(yaml_lines) + "\n")
