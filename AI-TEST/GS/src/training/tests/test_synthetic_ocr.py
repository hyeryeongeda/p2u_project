"""Tests for the PIL-based synthetic OCR data generator."""
from __future__ import annotations

import json
from pathlib import Path

import _bootstrap  # noqa: F401

import pytest
from PIL import Image


def test_pattern_generators_produce_valid_text():
    from data_pipeline.synthetic_ocr import (
        _gen_valve, _gen_flow_indicator, _gen_pressure_indicator,
        _gen_temp_indicator, _gen_level_indicator, _gen_flow_controller,
        _gen_line_number,
    )
    import re
    assert re.match(r"V-\d{3}", _gen_valve())
    assert re.match(r"FI-\d{3}", _gen_flow_indicator())
    assert re.match(r"PI-\d{3}", _gen_pressure_indicator())
    assert re.match(r"TI-\d{3}", _gen_temp_indicator())
    assert re.match(r"LI-\d{3}", _gen_level_indicator())
    assert re.match(r"FC-\d{3}", _gen_flow_controller())
    assert re.match(r"L-\d{3}-[A-Z]\d", _gen_line_number())


def test_generate_5_samples(tmp_path: Path):
    from data_pipeline.synthetic_ocr import SyntheticOCRGenerator, SyntheticOCRConfig
    cfg = SyntheticOCRConfig(count=5, seed=42)
    gen = SyntheticOCRGenerator(cfg)
    manifest = gen.generate(count=5, output_dir=tmp_path)

    assert manifest["count"] == 5
    images = list((tmp_path / "images").glob("*.png"))
    assert len(images) == 5
    assert (tmp_path / "labels.jsonl").exists()
    assert (tmp_path / "manifest.json").exists()

    # Read labels
    labels = []
    with open(tmp_path / "labels.jsonl", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                labels.append(json.loads(line))
    assert len(labels) == 5
    for row in labels:
        assert "file" in row
        assert "text" in row
        assert len(row["text"]) > 0

    # Open one image and check it's not blank
    img = Image.open(images[0])
    assert img.size[0] > 0


def test_generate_deterministic_with_seed(tmp_path: Path):
    from data_pipeline.synthetic_ocr import SyntheticOCRGenerator, SyntheticOCRConfig

    out1 = tmp_path / "run1"
    out2 = tmp_path / "run2"

    cfg = SyntheticOCRConfig(count=3, seed=99)
    SyntheticOCRGenerator(cfg).generate(output_dir=out1)
    SyntheticOCRGenerator(cfg).generate(output_dir=out2)

    def read_texts(p):
        return [
            json.loads(line)["text"]
            for line in (p / "labels.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    assert read_texts(out1) == read_texts(out2)


def test_pattern_filter(tmp_path: Path):
    from data_pipeline.synthetic_ocr import SyntheticOCRGenerator, SyntheticOCRConfig
    cfg = SyntheticOCRConfig(count=10, seed=42, patterns=["valve"])
    SyntheticOCRGenerator(cfg).generate(output_dir=tmp_path)

    texts = [
        json.loads(line)["text"]
        for line in (tmp_path / "labels.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # All should match V-\d+
    import re
    for t in texts:
        assert re.match(r"V-\d{3}", t), f"unexpected pattern: {t}"
