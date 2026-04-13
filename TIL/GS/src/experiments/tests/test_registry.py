"""Verify every registry entry can be instantiated and reports availability."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))


def test_list_all_returns_dict():
    import experiments._bootstrap  # noqa
    from registry import list_all
    snap = list_all()
    assert isinstance(snap, dict)
    expected = {"m4_detection", "m5_line", "m6_ocr", "m7_topology", "m10_vlm"}
    assert expected.issubset(snap.keys())


def test_every_registry_has_at_least_one_available():
    import experiments._bootstrap  # noqa
    from registry import list_all
    snap = list_all()
    for module_type, items in snap.items():
        # At least the primary wrapper should be installed (yolov8, hough, easyocr, rule_based, qwen)
        availability = [it.get("available") for it in items if isinstance(it, dict)]
        assert any(availability), f"No available models for {module_type}: {items}"


def test_unavailable_models_have_install_hints():
    import experiments._bootstrap  # noqa
    from registry import list_all
    snap = list_all()
    for module_type, items in snap.items():
        for it in items:
            if not it.get("available"):
                assert it.get("hint"), \
                    f"{module_type}/{it['name']} has no install hint"


def test_get_detector_factory():
    import experiments._bootstrap  # noqa
    from registry import get_detector
    from registry.base import BaseDetector
    d = get_detector("yolov8")
    assert isinstance(d, BaseDetector)


def test_get_detector_unknown_raises_keyerror():
    import experiments._bootstrap  # noqa
    from registry import get_detector
    import pytest
    with pytest.raises(KeyError):
        get_detector("nonexistent_model_xyz")


def test_stub_detector_raises_not_installed_on_load():
    import experiments._bootstrap  # noqa
    from registry import get_detector
    from registry.base import NotInstalledError
    import pytest
    d = get_detector("detectron2")
    assert d.is_available() is False
    with pytest.raises(NotInstalledError):
        d.load(weights="x")
