"""End-to-end smoke test: YOLOv8 on 5 sample images via SingleRun."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))


def test_yolov8_singlerun_on_samples(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.evaluator import load_eval_metadata
    from runner.single_run import SingleRun

    samples_dir = ROOT / "data" / "samples"
    if not samples_dir.exists():
        return  # not bundled in test env

    weights = ROOT.parent / "mockup" / "yolov8n.pt"
    if not weights.exists():
        return

    eval_meta = load_eval_metadata(samples_dir)
    eval_meta["use_full_val"] = False  # force DIY path

    runner = SingleRun(
        run_id="smoke_test",
        module_type="m4_detection",
        model_config={"name": "yolov8", "weights": str(weights)},
        params={"conf_threshold": 0.25, "nms_iou": 0.5, "imgsz": 640},
        eval_dataset_metadata=eval_meta,
        output_root=tmp_path,
        device="cpu",
    )
    result = runner.execute()
    assert result["status"] == "success", result
    assert "mAP_50" in result["metrics"]
    assert result["metrics"]["num_samples"] >= 1
    # Output artifacts written
    assert (tmp_path / "smoke_test" / "metrics.json").exists()
    assert (tmp_path / "smoke_test" / "config.yaml").exists()


def test_stub_singlerun_records_skipped(tmp_path):
    import experiments._bootstrap  # noqa
    from runner.evaluator import load_eval_metadata
    from runner.single_run import SingleRun

    samples_dir = ROOT / "data" / "samples"
    if not samples_dir.exists():
        return
    eval_meta = load_eval_metadata(samples_dir)

    runner = SingleRun(
        run_id="stub_test",
        module_type="m4_detection",
        model_config={"name": "detectron2", "weights": "x"},
        params={},
        eval_dataset_metadata=eval_meta,
        output_root=tmp_path,
    )
    result = runner.execute()
    assert result["status"] == "skipped"
    assert "detectron2" in result["error"].lower() or "not installed" in result["error"].lower()
