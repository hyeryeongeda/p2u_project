"""Web GUI for the experiment infrastructure.

Flask-based single-page app for editing configs, previewing grid combinations,
launching runs in the background, and browsing leaderboards.

Launch via ``python run.py gui`` from the ``experiments`` directory.
"""
from __future__ import annotations

# Self-contained bootstrap so `gui` modules can be imported both via
# `python run.py gui` (which already sets sys.path) and directly via
# `python -c "from gui.server import create_app"` from inside experiments/.
import sys as _sys
from pathlib import Path as _Path

_EXP_ROOT = _Path(__file__).resolve().parent.parent  # .../experiments
_PROJ_ROOT = _EXP_ROOT.parent                         # .../자율

for _p in (str(_EXP_ROOT), str(_PROJ_ROOT)):
    if _p not in _sys.path:
        _sys.path.insert(0, _p)

# Triggers mockup sys.path install + cv2.imread Unicode patch
import experiments._bootstrap  # noqa: F401, E402
