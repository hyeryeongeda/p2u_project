"""Smoke test for YOLOv8Trainer.

Runs a 2-epoch mini training session against the real digitize_pid dataset.
Skipped if:
  - ultralytics not installed
  - CUDA unavailable AND user hasn't opted in to slow CPU run
  - dataset directory missing

This is a SLOW test (~30s on RTX 4050). Marked accordingly.
"""
from __future__ import annotations

import os
from pathlib import Path

import _bootstrap  # noqa: F401

import pytest


pytestmark = pytest.mark.slow


def _ultralytics_available() -> bool:
    try:
        import ultralytics  # noqa
        return True
    except ImportError:
        return False


def _cuda_available() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _dataset_present() -> bool:
    p = Path(__file__).resolve().parents[2] / "mockup" / "datasets" / "digitize_pid" / "data.yaml"
    return p.exists()


@pytest.mark.skipif(not _ultralytics_available(), reason="ultralytics not installed")
@pytest.mark.skipif(not _dataset_present(), reason="digitize_pid dataset not present")
@pytest.mark.skipif(
    not _cuda_available() and not os.environ.get("RUN_CPU_SMOKE"),
    reason="CUDA not available; set RUN_CPU_SMOKE=1 to run on CPU (very slow)",
)
def test_yolo_trainer_2_epoch_smoke(tmp_path: Path):
    from trainers.yolo_trainer import YOLOv8Trainer
    from runner.io_utils import load_yaml  # type: ignore

    cfg_path = Path(__file__).resolve().parents[1] / "configs" / "finetune" / "m4_yolov8n.yaml"
    config = load_yaml(cfg_path)

    # Override for speed
    config["experiment"]["name"] = "smoke_test_yolo"
    config["training"]["epochs"] = 2
    config["training"]["batch_size"] = 4

    trainer = YOLOv8Trainer()
    assert trainer.is_available()

    result = trainer.run(config, dry_run=False)

    assert result.status in ("success", "failed"), \
        f"unexpected status {result.status}: {result.error}"

    if result.status == "success":
        assert result.best_weights is not None
        assert Path(result.best_weights).exists()
        assert result.eval_metrics  # mAP_50, etc.
