"""
sys.path bootstrap so `from modules.* import ...` resolves to ../mockup/modules/.

Also patches cv2.imread on import so non-ASCII paths (e.g. Korean ``자율``)
work on Windows. The mockup ``modules.utils.load_image_as_bgr`` calls
``cv2.imread(path, IMREAD_UNCHANGED)`` directly, which routes through C-level
``fopen`` and silently fails on UTF-8 paths in some Windows builds. We
substitute a wrapper that reads the file via ``numpy.fromfile`` (Python
stdlib, Unicode-safe) and decodes through ``cv2.imdecode``.

Idempotent — safe to import multiple times. Every file that touches the mockup
module surface should ``from experiments import _bootstrap  # noqa`` at the top.
"""
from __future__ import annotations

import sys
from pathlib import Path

EXPERIMENTS_ROOT: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = EXPERIMENTS_ROOT.parent
MOCKUP_ROOT: Path = PROJECT_ROOT / "mockup"

_INSTALLED = False
_CV2_PATCHED = False


def _install_sys_path() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    if not MOCKUP_ROOT.exists():
        raise RuntimeError(
            f"mockup directory not found at {MOCKUP_ROOT}. "
            f"experiments/ must live next to mockup/."
        )
    mockup_str = str(MOCKUP_ROOT)
    if mockup_str not in sys.path:
        sys.path.insert(0, mockup_str)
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
