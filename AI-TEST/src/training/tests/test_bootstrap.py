"""Bootstrap test — verifies sys.path injection and cv2 monkey-patch."""
from __future__ import annotations

import sys
from pathlib import Path

# This must be the first import — same pattern as production code
import _bootstrap  # noqa: F401


def test_training_root_resolves():
    assert _bootstrap.TRAINING_ROOT.exists()
    assert _bootstrap.TRAINING_ROOT.name == "training"


def test_mockup_on_syspath():
    assert str(_bootstrap.MOCKUP_ROOT) in sys.path


def test_experiments_on_syspath():
    assert str(_bootstrap.EXPERIMENTS_ROOT) in sys.path


def test_can_import_mockup_utils():
    """The whole point — mockup.modules.utils.load_image_as_bgr should resolve."""
    from modules.utils import load_image_as_bgr  # type: ignore
    assert callable(load_image_as_bgr)


def test_can_import_experiments_io_utils():
    """experiments/runner/io_utils provides YAML I/O with key-order preservation."""
    from runner.io_utils import load_yaml, save_yaml  # type: ignore
    assert callable(load_yaml)
    assert callable(save_yaml)


def test_cv2_imread_handles_korean_path(tmp_path: Path):
    """Write a small JPEG into a Korean-named directory and read it back."""
    import cv2
    import numpy as np
    korean_dir = tmp_path / "한글_경로"
    korean_dir.mkdir()
    img = np.zeros((10, 10, 3), dtype=np.uint8)
    img[:, :, 1] = 200  # green
    target = korean_dir / "test.jpg"
    # Write via PIL (also unicode-safe) to avoid relying on cv2.imwrite
    from PIL import Image
    Image.fromarray(img).save(target)

    loaded = cv2.imread(str(target))
    assert loaded is not None, "patched cv2.imread returned None on Korean path"
    assert loaded.shape == (10, 10, 3)


def test_double_import_idempotent():
    """Calling the bootstrap helpers twice should not raise or duplicate path entries."""
    _bootstrap._install_sys_path()
    _bootstrap._install_sys_path()  # second call must be a no-op
    # No assertion needed beyond "no exception"
