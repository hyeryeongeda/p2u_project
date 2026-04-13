"""Unit tests for registry_bridge.py.

Critical invariants:
  - YAML key order is preserved (uses experiments save_yaml internally)
  - Duplicate display names auto-version
  - Weights paths become POSIX relative
  - File lock works on Windows
"""
from __future__ import annotations

import shutil
from pathlib import Path

import _bootstrap  # noqa: F401

import pytest


@pytest.fixture
def isolated_grid_yaml(tmp_path: Path, monkeypatch):
    """Create a temporary copy of m4_symbol.yaml under a fake EXPERIMENTS_ROOT
    so the test doesn't pollute the real grid config."""
    import registry_bridge as rb
    from runner.io_utils import save_yaml  # type: ignore

    fake_exp = tmp_path / "experiments"
    grid_dir = fake_exp / "configs" / "grid"
    grid_dir.mkdir(parents=True)
    yaml_path = grid_dir / "m4_symbol.yaml"

    # Seed yaml with deliberate non-alphabetical key order to verify preservation
    seed = {
        "experiment": {
            "name": "m4_symbol_grid_search",
            "module_type": "m4_detection",
            "description": "test seed",
            "eval_dataset": "data/eval_set",
        },
        "grid": {
            "model": [
                {"name": "yolov8", "display": "yolov8n_existing", "weights": "../mockup/yolov8n.pt"},
            ],
            "conf_threshold": [0.25, 0.5],
        },
    }
    save_yaml(yaml_path, seed)

    # Patch the module-level constant
    monkeypatch.setattr(rb, "EXPERIMENTS_ROOT", fake_exp)
    yield yaml_path


def test_register_appends_new_entry(isolated_grid_yaml: Path, tmp_path: Path):
    from registry_bridge import register_to_experiments
    from runner.io_utils import load_yaml  # type: ignore

    weights = tmp_path / "fake_weights" / "best.pt"
    weights.parent.mkdir(parents=True)
    weights.write_bytes(b"weights")

    entry = register_to_experiments(
        weights_path=weights,
        module_type="m4_detection",
        trainer_name="yolov8",
        display_name="yolov8n_finetuned_v1",
    )

    assert entry["display"] == "yolov8n_finetuned_v1"
    assert entry["name"] == "yolov8"
    assert "best.pt" in entry["weights"]

    data = load_yaml(isolated_grid_yaml)
    models = data["grid"]["model"]
    assert len(models) == 2
    assert models[1]["display"] == "yolov8n_finetuned_v1"
    assert models[1]["name"] == "yolov8"


def test_register_duplicate_display_versions(isolated_grid_yaml: Path, tmp_path: Path):
    from registry_bridge import register_to_experiments
    from runner.io_utils import load_yaml  # type: ignore

    w = tmp_path / "best.pt"
    w.write_bytes(b"x")

    e1 = register_to_experiments(w, "m4_detection", "yolov8", "myrun")
    e2 = register_to_experiments(w, "m4_detection", "yolov8", "myrun")
    e3 = register_to_experiments(w, "m4_detection", "yolov8", "myrun")

    assert e1["display"] == "myrun"
    assert e2["display"] == "myrun_v2"
    assert e3["display"] == "myrun_v3"

    data = load_yaml(isolated_grid_yaml)
    displays = [m["display"] for m in data["grid"]["model"]]
    assert "myrun" in displays
    assert "myrun_v2" in displays
    assert "myrun_v3" in displays


def test_register_preserves_key_order(isolated_grid_yaml: Path, tmp_path: Path):
    from registry_bridge import register_to_experiments

    w = tmp_path / "best.pt"
    w.write_bytes(b"x")
    register_to_experiments(w, "m4_detection", "yolov8", "neww")

    raw = isolated_grid_yaml.read_text(encoding="utf-8")
    # 'experiment' must appear before 'grid'
    assert raw.index("experiment:") < raw.index("grid:")
    # Inside experiment, name must appear before module_type (seed order)
    e_block_start = raw.index("experiment:")
    g_block_start = raw.index("grid:")
    e_block = raw[e_block_start:g_block_start]
    assert e_block.index("name:") < e_block.index("module_type:")


def test_register_unknown_module_type_raises(tmp_path: Path):
    from registry_bridge import register_to_experiments
    w = tmp_path / "x.pt"
    w.write_bytes(b"")
    with pytest.raises(ValueError):
        register_to_experiments(w, "m99_unknown", "yolov8", "test")


def test_register_missing_grid_yaml_raises(isolated_grid_yaml: Path, tmp_path: Path):
    from registry_bridge import register_to_experiments
    isolated_grid_yaml.unlink()
    w = tmp_path / "x.pt"
    w.write_bytes(b"")
    with pytest.raises(FileNotFoundError):
        register_to_experiments(w, "m4_detection", "yolov8", "test")


def test_list_registered(isolated_grid_yaml: Path, tmp_path: Path):
    from registry_bridge import register_to_experiments, list_registered

    w = tmp_path / "x.pt"
    w.write_bytes(b"")
    register_to_experiments(w, "m4_detection", "yolov8", "added_one")

    entries = list_registered("m4_detection")
    assert len(entries) == 2
    assert entries[0]["display"] == "yolov8n_existing"
    assert entries[1]["display"] == "added_one"


def test_relative_weights_path_uses_forward_slashes(isolated_grid_yaml: Path, tmp_path: Path):
    from registry_bridge import register_to_experiments

    w = tmp_path / "deep" / "weights" / "best.pt"
    w.parent.mkdir(parents=True)
    w.write_bytes(b"x")
    entry = register_to_experiments(w, "m4_detection", "yolov8", "test")
    assert "\\" not in entry["weights"]
    assert "best.pt" in entry["weights"]
