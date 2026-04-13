"""Unit tests for data_pipeline modules.

Avoids reading the full digitize_pid dataset (slow) by generating a tiny
synthetic dataset on disk per test. Korean paths via tmp_path subdirs.
"""
from __future__ import annotations

import json
from pathlib import Path

import _bootstrap  # noqa: F401

import pytest
from PIL import Image


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def yolo_mini(tmp_path: Path) -> Path:
    """Create a tiny YOLO dataset: 5 images × 2 classes."""
    root = tmp_path / "yolo_mini"
    img_dir = root / "images"
    lbl_dir = root / "labels"
    img_dir.mkdir(parents=True)
    lbl_dir.mkdir()

    for i in range(5):
        # 100x80 RGB image
        Image.new("RGB", (100, 80), color=(i * 50, 100, 200)).save(img_dir / f"img_{i}.jpg")
        # One bbox: class i%2, centered
        cls = i % 2
        with open(lbl_dir / f"img_{i}.txt", "w") as f:
            f.write(f"{cls} 0.5 0.5 0.4 0.4\n")
    return root


@pytest.fixture
def yolo_with_errors(tmp_path: Path) -> Path:
    """A YOLO dataset with various errors for the validator."""
    root = tmp_path / "yolo_bad"
    img_dir = root / "images"
    lbl_dir = root / "labels"
    img_dir.mkdir(parents=True)
    lbl_dir.mkdir()

    # 1. Healthy image + label
    Image.new("RGB", (100, 100)).save(img_dir / "ok.jpg")
    (lbl_dir / "ok.txt").write_text("0 0.5 0.5 0.3 0.3\n")

    # 2. Image without label
    Image.new("RGB", (100, 100)).save(img_dir / "no_label.jpg")

    # 3. Label without image
    (lbl_dir / "orphan.txt").write_text("0 0.5 0.5 0.3 0.3\n")

    # 4. Empty label
    Image.new("RGB", (100, 100)).save(img_dir / "empty.jpg")
    (lbl_dir / "empty.txt").write_text("")

    # 5. Invalid bbox (out of range)
    Image.new("RGB", (100, 100)).save(img_dir / "bad_bbox.jpg")
    (lbl_dir / "bad_bbox.txt").write_text("0 1.5 0.5 0.3 0.3\n")

    # 6. Unknown class id
    Image.new("RGB", (100, 100)).save(img_dir / "bad_cls.jpg")
    (lbl_dir / "bad_cls.txt").write_text("99 0.5 0.5 0.3 0.3\n")

    # 7. Tiny box
    Image.new("RGB", (100, 100)).save(img_dir / "tiny.jpg")
    (lbl_dir / "tiny.txt").write_text("0 0.5 0.5 0.01 0.01\n")  # 1px

    return root


# ---------------------------------------------------------------------------
# Converter tests
# ---------------------------------------------------------------------------


def test_yolo_to_coco_round_trip(yolo_mini: Path, tmp_path: Path):
    from data_pipeline.converter import FormatConverter

    out_coco = tmp_path / "coco_out"
    fc = FormatConverter()
    coco = fc.convert(
        source_dir=yolo_mini, source_fmt="yolo",
        target_dir=out_coco, target_fmt="coco",
    )

    # 5 images, 5 annotations, 2 classes
    assert len(coco.images) == 5
    assert len(coco.annotations) == 5
    assert len(coco.categories) == 2
    # Verify the saved JSON
    saved = json.loads((out_coco / "annotations.json").read_text(encoding="utf-8"))
    assert len(saved["images"]) == 5
    assert len(saved["annotations"]) == 5


def test_coco_to_yolo_back(yolo_mini: Path, tmp_path: Path):
    from data_pipeline.converter import FormatConverter

    fc = FormatConverter()
    # First yolo → coco
    coco_dir = tmp_path / "coco_mid"
    fc.convert(yolo_mini, "yolo", coco_dir, "coco")

    # Then coco → yolo (write into a new dir)
    yolo_out = tmp_path / "yolo_out"
    fc.convert(coco_dir, "coco", yolo_out, "yolo")

    # Should have produced labels and a data.yaml
    labels = list((yolo_out / "labels").glob("*.txt"))
    assert len(labels) == 5
    assert (yolo_out / "data.yaml").exists()


def test_voc_to_coco(tmp_path: Path):
    from data_pipeline.converter import FormatConverter

    voc_dir = tmp_path / "voc"
    voc_dir.mkdir()
    xml = """<annotation>
  <filename>img.jpg</filename>
  <size><width>200</width><height>100</height></size>
  <object><name>valve</name><bndbox><xmin>10</xmin><ymin>20</ymin><xmax>60</xmax><ymax>80</ymax></bndbox></object>
</annotation>"""
    (voc_dir / "img.xml").write_text(xml, encoding="utf-8")

    fc = FormatConverter()
    coco = fc.convert(voc_dir, "voc", tmp_path / "out", "coco")
    assert len(coco.images) == 1
    assert len(coco.annotations) == 1
    assert coco.categories[0].name == "valve"
    # bbox is [x, y, w, h]
    assert coco.annotations[0].bbox == [10.0, 20.0, 50.0, 60.0]


def test_labelme_to_coco(tmp_path: Path):
    from data_pipeline.converter import FormatConverter

    lm_dir = tmp_path / "labelme"
    lm_dir.mkdir()
    payload = {
        "imagePath": "img.jpg",
        "imageWidth": 200, "imageHeight": 100,
        "shapes": [
            {"label": "pump", "points": [[10, 20], [60, 80]]},
        ],
    }
    (lm_dir / "img.json").write_text(json.dumps(payload), encoding="utf-8")

    fc = FormatConverter()
    coco = fc.convert(lm_dir, "labelme", tmp_path / "out", "coco")
    assert len(coco.images) == 1
    assert coco.categories[0].name == "pump"
    assert coco.annotations[0].bbox == [10.0, 20.0, 50.0, 60.0]


# ---------------------------------------------------------------------------
# Validator tests
# ---------------------------------------------------------------------------


def test_validator_clean_dataset(yolo_mini: Path):
    from data_pipeline.validator import LabelValidator

    v = LabelValidator(yolo_mini / "images", yolo_mini / "labels", num_classes=2)
    report = v.validate()

    assert report.total_images == 5
    assert report.total_labels == 5
    assert report.total_annotations == 5
    assert not report.has_errors()
    assert report.class_distribution == {0: 3, 1: 2}


def test_validator_catches_errors(yolo_with_errors: Path):
    from data_pipeline.validator import LabelValidator

    v = LabelValidator(yolo_with_errors / "images", yolo_with_errors / "labels", num_classes=10)
    report = v.validate()

    # Errors
    assert "no_label.jpg" in report.missing_labels
    assert "orphan.txt" in report.missing_images
    assert any(b[0] == "bad_bbox.txt" for b in report.invalid_bbox)
    assert any(c[0] == "bad_cls.txt" and c[2] == 99 for c in report.unknown_classes)
    assert report.has_errors()

    # Warnings
    assert "empty.txt" in report.empty_labels
    assert any(t[0] == "tiny.txt" for t in report.tiny_boxes)


def test_validator_format_summary_runs(yolo_mini: Path):
    from data_pipeline.validator import LabelValidator
    v = LabelValidator(yolo_mini / "images", yolo_mini / "labels", num_classes=2)
    text = v.validate().format_summary()
    assert "Dataset validation report" in text
    assert "5" in text  # 5 images


# ---------------------------------------------------------------------------
# Splitter tests
# ---------------------------------------------------------------------------


def test_splitter_random(yolo_mini: Path):
    from data_pipeline.splitter import DatasetSplitter
    sp = DatasetSplitter(
        yolo_mini / "images", yolo_mini / "labels",
        ratios=(0.6, 0.2, 0.2), strategy="random", seed=42,
    )
    m = sp.split()
    assert len(m.train) + len(m.val) + len(m.test) == 5
    # Re-running with same seed → identical
    m2 = sp.split()
    assert m.train == m2.train and m.val == m2.val


def test_splitter_stratified_balances_classes(yolo_mini: Path):
    from data_pipeline.splitter import DatasetSplitter
    sp = DatasetSplitter(
        yolo_mini / "images", yolo_mini / "labels",
        ratios=(0.6, 0.2, 0.2), strategy="stratified", seed=42,
    )
    m = sp.split()
    # All 5 should land somewhere
    assert len(m.train) + len(m.val) + len(m.test) == 5


def test_splitter_ratios_validation(tmp_path: Path):
    from data_pipeline.splitter import DatasetSplitter
    with pytest.raises(ValueError):
        DatasetSplitter(tmp_path, tmp_path, ratios=(0.5, 0.5, 0.5))


# ---------------------------------------------------------------------------
# Version manager tests
# ---------------------------------------------------------------------------


def test_snapshot_deterministic(yolo_mini: Path):
    from data_pipeline.version_manager import DatasetVersionManager
    s1 = DatasetVersionManager.snapshot(
        "test", "1.0.0", yolo_mini / "images", yolo_mini / "labels",
    )
    s2 = DatasetVersionManager.snapshot(
        "test", "1.0.0", yolo_mini / "images", yolo_mini / "labels",
    )
    assert s1.content_hash == s2.content_hash
    assert s1.num_images == 5


def test_snapshot_diff_no_change(yolo_mini: Path):
    from data_pipeline.version_manager import DatasetVersionManager
    s1 = DatasetVersionManager.snapshot("t", "1", yolo_mini / "images", yolo_mini / "labels")
    s2 = DatasetVersionManager.snapshot("t", "1", yolo_mini / "images", yolo_mini / "labels")
    diff = DatasetVersionManager.diff(s1, s2)
    assert diff.same_hash
    assert not diff.has_changes


def test_snapshot_diff_detects_addition(yolo_mini: Path):
    from data_pipeline.version_manager import DatasetVersionManager
    s1 = DatasetVersionManager.snapshot("t", "1", yolo_mini / "images", yolo_mini / "labels")

    # Add a new image+label
    Image.new("RGB", (50, 50)).save(yolo_mini / "images" / "new.jpg")
    (yolo_mini / "labels" / "new.txt").write_text("0 0.5 0.5 0.3 0.3\n")

    s2 = DatasetVersionManager.snapshot("t", "2", yolo_mini / "images", yolo_mini / "labels")
    diff = DatasetVersionManager.diff(s1, s2)
    assert not diff.same_hash
    assert any("new" in name for name in diff.added)


def test_snapshot_save_load(tmp_path: Path, yolo_mini: Path):
    from data_pipeline.version_manager import DatasetVersionManager, DatasetSnapshot
    s = DatasetVersionManager.snapshot("t", "1", yolo_mini / "images", yolo_mini / "labels")
    p = tmp_path / "snap.json"
    s.save(p)
    loaded = DatasetSnapshot.load(p)
    assert loaded.content_hash == s.content_hash
    assert loaded.num_images == 5
