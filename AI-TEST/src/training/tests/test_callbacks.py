"""Unit tests for callbacks/checkpoint.py, early_stopping.py, metric_logger.py."""
from __future__ import annotations

from pathlib import Path

import _bootstrap  # noqa: F401

import pytest


# ---------------------------------------------------------------------------
# CheckpointCallback
# ---------------------------------------------------------------------------


def test_checkpoint_saves_best_and_last(tmp_path: Path):
    from callbacks.checkpoint import CheckpointCallback

    state = tmp_path / "state.pt"
    state.write_bytes(b"epoch_0")

    cb = CheckpointCallback(tmp_path / "ckpt", monitor="val/mAP50", mode="max",
                            save_period=2)
    cb.on_epoch_end(0, {"val/mAP50": 0.5}, state)

    state.write_bytes(b"epoch_1")
    cb.on_epoch_end(1, {"val/mAP50": 0.6}, state)  # improved + period match (epoch+1==2)

    state.write_bytes(b"epoch_2")
    cb.on_epoch_end(2, {"val/mAP50": 0.55}, state)  # not improved

    summary = cb.finalize()
    assert summary["best_value"] == 0.6
    assert summary["best_epoch"] == 1
    assert (tmp_path / "ckpt" / "best.pt").exists()
    assert (tmp_path / "ckpt" / "last.pt").exists()
    # Periodic save at epoch_1 (epoch+1==2)
    assert (tmp_path / "ckpt" / "epoch_002.pt").exists()
    # last.pt should be most recent (epoch_2)
    assert (tmp_path / "ckpt" / "last.pt").read_bytes() == b"epoch_2"
    # best.pt should be epoch_1
    assert (tmp_path / "ckpt" / "best.pt").read_bytes() == b"epoch_1"


def test_checkpoint_min_mode(tmp_path: Path):
    from callbacks.checkpoint import CheckpointCallback

    state = tmp_path / "s.pt"
    state.write_bytes(b"a")

    cb = CheckpointCallback(tmp_path / "c", monitor="val/loss", mode="min")
    cb.on_epoch_end(0, {"val/loss": 1.0}, state)
    cb.on_epoch_end(1, {"val/loss": 0.5}, state)
    cb.on_epoch_end(2, {"val/loss": 0.7}, state)

    s = cb.finalize()
    assert s["best_value"] == 0.5


def test_checkpoint_mode_validation(tmp_path: Path):
    from callbacks.checkpoint import CheckpointCallback
    with pytest.raises(ValueError):
        CheckpointCallback(tmp_path, mode="other")


# ---------------------------------------------------------------------------
# EarlyStoppingCallback
# ---------------------------------------------------------------------------


def test_early_stopping_triggers():
    from callbacks.early_stopping import EarlyStoppingCallback

    es = EarlyStoppingCallback(monitor="val/mAP50", mode="max", patience=3)
    assert not es.on_epoch_end(0, {"val/mAP50": 0.5})
    assert not es.on_epoch_end(1, {"val/mAP50": 0.6})
    assert not es.on_epoch_end(2, {"val/mAP50": 0.55})
    assert not es.on_epoch_end(3, {"val/mAP50": 0.54})
    # 3 bad epochs in a row → stop
    stopped = es.on_epoch_end(4, {"val/mAP50": 0.53})
    assert stopped is True
    assert es.best_value == 0.6
    assert es.best_epoch == 1


def test_early_stopping_min_mode():
    from callbacks.early_stopping import EarlyStoppingCallback
    es = EarlyStoppingCallback(monitor="val/loss", mode="min", patience=2)
    es.on_epoch_end(0, {"val/loss": 1.0})
    es.on_epoch_end(1, {"val/loss": 0.5})
    es.on_epoch_end(2, {"val/loss": 0.6})
    assert es.on_epoch_end(3, {"val/loss": 0.7})  # patience hit
    assert es.best_value == 0.5


def test_early_stopping_missing_metric():
    from callbacks.early_stopping import EarlyStoppingCallback
    es = EarlyStoppingCallback(monitor="val/mAP50", patience=2)
    # If monitored metric is missing, should not stop and not crash
    assert not es.on_epoch_end(0, {"other_metric": 1.0})
    assert es.best_value is None


# ---------------------------------------------------------------------------
# MetricLogger
# ---------------------------------------------------------------------------


def test_metric_logger_writes_csv_and_jsonl(tmp_path: Path):
    from callbacks.metric_logger import MetricLogger

    log = MetricLogger(tmp_path)
    log.log_epoch(0, {"train/loss": 1.2, "val/mAP50": 0.4})
    log.log_epoch(1, {"train/loss": 0.9, "val/mAP50": 0.5})
    log.close()

    csv_path = tmp_path / "metrics.csv"
    jsonl_path = tmp_path / "metrics.jsonl"
    assert csv_path.exists()
    assert jsonl_path.exists()

    csv_lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert csv_lines[0].startswith("epoch")
    assert len(csv_lines) == 3  # header + 2 rows

    jsonl_lines = jsonl_path.read_text(encoding="utf-8").splitlines()
    assert len(jsonl_lines) == 2


def test_metric_logger_dynamic_columns(tmp_path: Path):
    """New keys appearing in row N should expand the CSV header."""
    from callbacks.metric_logger import MetricLogger
    import csv

    log = MetricLogger(tmp_path)
    log.log_epoch(0, {"train/loss": 1.0})
    log.log_epoch(1, {"train/loss": 0.5, "val/mAP50": 0.4})  # new column

    with open(tmp_path / "metrics.csv", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) == 2
    assert "val/mAP50" in rows[1]
