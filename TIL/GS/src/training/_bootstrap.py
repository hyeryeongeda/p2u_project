"""
sys.path bootstrap for the training package.

Adds two source roots:
  1. ``../mockup``  — so ``from modules.utils import load_image_as_bgr`` works
     (mockup's image utilities are Korean-path safe).
  2. ``../experiments`` — so ``from runner.io_utils import load_yaml, save_yaml``
     reuses the canonical YAML I/O (sort_keys=False, key-order preserving)
     and ``from gui.jobs import start`` is available when training is launched
     from inside the GUI process.

Also patches ``cv2.imread`` on import so non-ASCII Windows paths (e.g. Korean
``자율``) work — same monkey-patch as ``experiments/_bootstrap.py``.

Idempotent — every training/* module that needs the mockup or experiments
surface should do ``import _bootstrap  # noqa: F401`` at the top before any
module-level imports of ``modules.*`` or ``runner.*``.
"""
from __future__ import annotations

import sys
from pathlib import Path

TRAINING_ROOT: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = TRAINING_ROOT.parent
MOCKUP_ROOT: Path = PROJECT_ROOT / "mockup"
EXPERIMENTS_ROOT: Path = PROJECT_ROOT / "experiments"

_INSTALLED = False
_CV2_PATCHED = False


def _install_sys_path() -> None:
    global _INSTALLED
    if _INSTALLED:
        return

    if not MOCKUP_ROOT.exists():
        raise RuntimeError(
            f"mockup directory not found at {MOCKUP_ROOT}. "
            f"training/ must live next to mockup/ and experiments/."
        )
    if not EXPERIMENTS_ROOT.exists():
        raise RuntimeError(
            f"experiments directory not found at {EXPERIMENTS_ROOT}. "
            f"training/ depends on experiments/runner/io_utils.py for YAML I/O."
        )

    # Insert in reverse priority order (last inserted = first searched)
    for p in (MOCKUP_ROOT, EXPERIMENTS_ROOT, TRAINING_ROOT):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)

    _INSTALLED = True


def _patch_cv2_imread() -> None:
    """Replace cv2.imread with a Unicode-safe variant that uses np.fromfile."""
    global _CV2_PATCHED
    if _CV2_PATCHED:
        return
    try:
        import cv2
        import numpy as np
    except ImportError:
        return  # cv2 not installed — nothing to patch

    _orig_imread = cv2.imread

    def _safe_imread(filename, flags=cv2.IMREAD_COLOR):
        try:
            data = np.fromfile(str(filename), dtype=np.uint8)
            if data.size == 0:
                return None
            return cv2.imdecode(data, flags)
        except Exception:
            try:
                return _orig_imread(filename, flags)
            except Exception:
                return None

    cv2.imread = _safe_imread  # type: ignore[assignment]
    _CV2_PATCHED = True


_install_sys_path()
_patch_cv2_imread()
