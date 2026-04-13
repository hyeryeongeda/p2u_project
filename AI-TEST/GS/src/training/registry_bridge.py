"""Bridge from training output → experiments grid YAML.

When a trainer produces a fresh ``best.pt``, this module appends a new
model entry to ``experiments/configs/grid/<module>.yaml`` so the next
``run.py grid`` (or GUI Run tab) sees it as a new candidate.

Key invariants:
  - YAML key order is preserved (uses experiments.runner.io_utils.save_yaml).
  - Duplicate display names are auto-versioned: ``foo`` → ``foo_v2`` → ``foo_v3``.
  - Weights paths are stored as forward-slash relatives anchored at
    ``experiments/configs/grid/`` (e.g. ``../../../training/runs/.../best.pt``).
  - File-locked on Windows via msvcrt to handle two trainers finishing
    at the same time (rare but cheap to defend).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import _bootstrap  # noqa: F401  # ensures experiments/runner on sys.path

from runner.io_utils import load_yaml, save_yaml  # type: ignore  # noqa: E402


TRAINING_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = TRAINING_ROOT.parent
EXPERIMENTS_ROOT = PROJECT_ROOT / "experiments"

# Module type → grid yaml mapping
GRID_YAML_BY_MODULE: dict[str, str] = {
    "m4_detection": "configs/grid/m4_symbol.yaml",
    "m5_line": "configs/grid/m5_pipe.yaml",
    "m6_ocr": "configs/grid/m6_ocr.yaml",
    "m7_topology": "configs/grid/m7_topology.yaml",
    "m10_vlm": "configs/grid/m10_vlm.yaml",
}

# Trainer name → registry name in experiments side. Trainers produce different
# kinds of weights and the experiments registry uses a different name space.
TRAINER_TO_REGISTRY_NAME: dict[str, str] = {
    "yolov8": "yolov8",
    "yolo": "yolov8",
    "trocr": "trocr",
    "qwen_vl_lora": "qwen_vl",
    "vlm_lora": "qwen_vl",
    "relationformer": "relationformer",
}


# ---------------------------------------------------------------------------
# File locking (Windows-safe)
# ---------------------------------------------------------------------------


class _FileLock:
    """Cross-platform exclusive file lock context manager.

    Uses msvcrt on Windows, fcntl on POSIX. Lock is held on a sentinel
    file (``.lock`` next to the target yaml) so it doesn't fight with
    the actual write operation.
    """

    def __init__(self, lock_path: Path, timeout_s: float = 30.0) -> None:
        self.lock_path = lock_path
        self.timeout_s = timeout_s
        self._fp = None

    def __enter__(self):
        import time
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = open(self.lock_path, "wb")
        deadline = time.monotonic() + self.timeout_s
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(self._fp.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"could not acquire lock {self.lock_path}")
                time.sleep(0.1)

    def __exit__(self, exc_type, exc, tb):
        try:
            if self._fp is not None:
                if sys.platform == "win32":
                    import msvcrt
                    try:
                        msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                else:
                    import fcntl
                    fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
                self._fp.close()
        finally:
            try:
                if self.lock_path.exists():
                    os.remove(self.lock_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def _to_grid_relative(weights_path: str | Path) -> str:
    """Convert an absolute weights path to a relative path anchored at
    ``experiments/configs/grid/``.

    Forward-slash POSIX style — yaml stays platform-neutral.
    """
    weights = Path(weights_path).resolve()
    grid_dir = (EXPERIMENTS_ROOT / "configs" / "grid").resolve()
    try:
        rel = os.path.relpath(weights, start=grid_dir)
    except ValueError:
        # Different drive — fall back to absolute
        rel = str(weights)
    return Path(rel).as_posix()


def _unique_display_name(existing: list[dict], desired: str) -> str:
    """Return ``desired`` if unused, otherwise append ``_v2``, ``_v3``..."""
    used = {m.get("display") for m in existing if isinstance(m, dict)}
    if desired not in used:
        return desired
    n = 2
    while f"{desired}_v{n}" in used:
        n += 1
    return f"{desired}_v{n}"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def register_to_experiments(
    weights_path: str | Path,
    module_type: str,
    trainer_name: str,
    display_name: str,
    extra_kwargs: dict | None = None,
) -> dict:
    """Append a new model entry to the appropriate experiments grid YAML.

    Args:
        weights_path: Absolute path to the trained weights file or directory.
        module_type:  e.g. ``"m4_detection"`` — picks which grid yaml.
        trainer_name: The trainer registry key (``yolov8``, ``trocr``, ...).
        display_name: Human-readable model name. Auto-versioned on dup.
        extra_kwargs: Optional extra keys for the model entry (e.g. ``text_prompt``).

    Returns:
        dict with ``display``, ``name``, ``weights``, ``grid_yaml`` paths.

    Raises:
        ValueError: if module_type is unknown.
        FileNotFoundError: if grid yaml doesn't exist.
    """
    if module_type not in GRID_YAML_BY_MODULE:
        raise ValueError(
            f"unknown module_type: {module_type}. "
            f"Known: {sorted(GRID_YAML_BY_MODULE.keys())}"
        )

    grid_yaml = (EXPERIMENTS_ROOT / GRID_YAML_BY_MODULE[module_type]).resolve()
    if not grid_yaml.exists():
        raise FileNotFoundError(f"grid yaml not found: {grid_yaml}")

    registry_name = TRAINER_TO_REGISTRY_NAME.get(trainer_name, trainer_name)
    rel_weights = _to_grid_relative(weights_path)

    lock_path = grid_yaml.with_suffix(grid_yaml.suffix + ".lock")
    with _FileLock(lock_path):
        data = load_yaml(grid_yaml)
        if "grid" not in data:
            data["grid"] = {}
        if "model" not in data["grid"] or not isinstance(data["grid"]["model"], list):
            data["grid"]["model"] = []

        existing_models = data["grid"]["model"]
        display = _unique_display_name(existing_models, display_name)

        entry: dict = {
            "name": registry_name,
            "display": display,
            "weights": rel_weights,
        }
        if extra_kwargs:
            entry.update(extra_kwargs)

        existing_models.append(entry)
        save_yaml(grid_yaml, data)

    # grid_yaml display path: prefer relative to PROJECT_ROOT, fall back to absolute
    try:
        grid_yaml_display = grid_yaml.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        grid_yaml_display = grid_yaml.as_posix()

    return {
        "display": display,
        "name": registry_name,
        "weights": rel_weights,
        "grid_yaml": grid_yaml_display,
        "module_type": module_type,
    }


def list_registered(module_type: str) -> list[dict]:
    """Return all model entries currently in the given module's grid yaml."""
    if module_type not in GRID_YAML_BY_MODULE:
        raise ValueError(f"unknown module_type: {module_type}")
    grid_yaml = (EXPERIMENTS_ROOT / GRID_YAML_BY_MODULE[module_type]).resolve()
    if not grid_yaml.exists():
        return []
    data = load_yaml(grid_yaml)
    return list(data.get("grid", {}).get("model", []) or [])
