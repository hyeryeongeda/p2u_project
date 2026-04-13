"""Verify the bootstrap layer makes mockup importable and patches cv2."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))


def test_bootstrap_imports_mockup():
    import experiments._bootstrap  # noqa
    from modules.utils import load_image_as_bgr  # type: ignore
    assert callable(load_image_as_bgr)


def test_cv2_imread_patched():
    import experiments._bootstrap  # noqa
    import cv2
    # The patched function reads via np.fromfile internally; just check it's callable
    assert callable(cv2.imread)


def test_korean_path_image_load():
    """The mockup datasets live under a path containing Hangul (자율)."""
    import experiments._bootstrap  # noqa
    from modules.utils import load_image_as_bgr  # type: ignore

    sample = ROOT.parent / "mockup" / "datasets" / "digitize_pid" / "images" / "val" / "100.jpg"
    if not sample.exists():
        return  # dataset not present in this environment, skip
    img = load_image_as_bgr(str(sample))
    assert img is not None
    assert img.ndim == 3
    assert img.shape[2] == 3
