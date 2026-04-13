"""Verify grid combination generation produces correct cartesian products."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))


def test_generate_combinations_cartesian(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    cfg = tmp_path / "test_grid.yaml"
    cfg.write_text(
        """
experiment:
  name: test_grid
  module_type: m4_detection
  eval_dataset: data/samples
grid:
  model:
    - name: yolov8
      weights: a.pt
    - name: yolov8
      weights: b.pt
  conf_threshold: [0.1, 0.25, 0.5]
  nms_iou: [0.5, 0.7]
""",
        encoding="utf-8",
    )
    runner = GridSearchRunner(cfg, output_root=tmp_path / "out")
    combos = runner.generate_combinations()
    assert len(combos) == 2 * 3 * 2  # 12

    weights_seen = {c["model"]["weights"] for c in combos}
    assert weights_seen == {"a.pt", "b.pt"}

    confs = {c["conf_threshold"] for c in combos}
    assert confs == {0.1, 0.25, 0.5}


def test_generate_preserves_model_specific_kwargs(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    cfg = tmp_path / "test_grid.yaml"
    cfg.write_text(
        """
experiment:
  name: test_grid
  module_type: m4_detection
  eval_dataset: data/samples
grid:
  model:
    - name: yolov8
      weights: a.pt
    - name: grounding_dino
      text_prompt: "valve."
      box_threshold: 0.35
  conf_threshold: [0.25]
""",
        encoding="utf-8",
    )
    runner = GridSearchRunner(cfg, output_root=tmp_path / "out")
    combos = runner.generate_combinations()
    assert len(combos) == 2

    yolo = next(c for c in combos if c["model"]["name"] == "yolov8")
    gdino = next(c for c in combos if c["model"]["name"] == "grounding_dino")
    assert "text_prompt" in gdino["model"]
    assert "text_prompt" not in yolo["model"]
    assert yolo["model"]["weights"] == "a.pt"
    assert gdino["model"]["box_threshold"] == 0.35


def test_grid_dryrun_via_cli(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    cfg = tmp_path / "test_grid.yaml"
    cfg.write_text(
        """
experiment:
  name: test_grid_dryrun
  module_type: m4_detection
  eval_dataset: data/samples
grid:
  model:
    - name: yolov8
      weights: a.pt
  conf_threshold: [0.1]
  nms_iou: [0.5]
""",
        encoding="utf-8",
    )
    runner = GridSearchRunner(cfg, output_root=tmp_path / "out")
    combos = runner.generate_combinations()
    assert len(combos) == 1


def _make_filter_cfg(tmp_path):
    cfg = tmp_path / "test_filter.yaml"
    cfg.write_text(
        """
experiment:
  name: test_filter
  module_type: m4_detection
  eval_dataset: data/samples
grid:
  model:
    - name: yolov8
      display: yolov8_coco
      weights: a.pt
    - name: yolov8
      display: yolov8_finetuned
      weights: b.pt
    - name: grounding_dino
      display: gdino
  conf_threshold: [0.1, 0.25]
  nms_iou: [0.5]
""",
        encoding="utf-8",
    )
    return cfg


def test_only_models_filter_by_display(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    runner = GridSearchRunner(_make_filter_cfg(tmp_path), output_root=tmp_path / "out")
    combos = runner.generate_combinations(only_models=["yolov8_finetuned"])
    assert len(combos) == 2
    assert all(c["model"]["display"] == "yolov8_finetuned" for c in combos)


def test_only_models_filter_by_name(tmp_path):
    """Filter by registry name matches all entries sharing that name."""
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    runner = GridSearchRunner(_make_filter_cfg(tmp_path), output_root=tmp_path / "out")
    combos = runner.generate_combinations(only_models=["yolov8"])
    assert len(combos) == 4  # 2 yolov8 entries × 2 conf values
    displays = {c["model"]["display"] for c in combos}
    assert displays == {"yolov8_coco", "yolov8_finetuned"}


def test_exclude_models_filter(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    runner = GridSearchRunner(_make_filter_cfg(tmp_path), output_root=tmp_path / "out")
    combos = runner.generate_combinations(exclude_models=["gdino"])
    assert len(combos) == 4
    assert not any(c["model"].get("display") == "gdino" for c in combos)


def test_only_and_exclude_combined(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner

    runner = GridSearchRunner(_make_filter_cfg(tmp_path), output_root=tmp_path / "out")
    combos = runner.generate_combinations(
        only_models=["yolov8"], exclude_models=["yolov8_coco"]
    )
    assert len(combos) == 2
    assert all(c["model"]["display"] == "yolov8_finetuned" for c in combos)


def test_filter_empty_result_raises(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.grid_search import GridSearchRunner
    import pytest

    runner = GridSearchRunner(_make_filter_cfg(tmp_path), output_root=tmp_path / "out")
    with pytest.raises(ValueError, match="No models"):
        runner.run(only_models=["nonexistent"])


def test_combo_run_id_is_deterministic_and_unique(tmp_path):
    """Same combo → same id; different combos → different ids."""
    import experiments._bootstrap  # noqa
    from runner.io_utils import combo_run_id

    a = {"model": {"name": "yolov8", "display": "y1", "weights": "a.pt"},
         "conf_threshold": 0.25}
    a_again = {"model": {"name": "yolov8", "display": "y1", "weights": "a.pt"},
               "conf_threshold": 0.25}
    b = {"model": {"name": "yolov8", "display": "y1", "weights": "a.pt"},
         "conf_threshold": 0.5}
    c = {"model": {"name": "yolov8", "display": "y2", "weights": "b.pt"},
         "conf_threshold": 0.25}

    assert combo_run_id(a) == combo_run_id(a_again)
    assert combo_run_id(a) != combo_run_id(b)
    assert combo_run_id(a) != combo_run_id(c)
    assert combo_run_id(a).startswith("exp_y1_")
    assert combo_run_id(c).startswith("exp_y2_")
