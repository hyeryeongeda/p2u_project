"""Checkpoint callback — save weights at intervals + best/last tracking.

Most production trainers (ultralytics, HF Trainer) ship their own
checkpoint logic. This callback is a fallback for trainers that don't.
"""
from __future__ import annotations

import shutil
from pathlib import Path


class CheckpointCallback:
    """Track best metric and save weights periodically.

    Usage:
        cb = CheckpointCallback(save_dir, monitor="val/mAP50", mode="max",
                                save_period=10, save_best=True, save_last=True)
        for epoch in range(epochs):
            ...
            cb.on_epoch_end(epoch, metrics={"val/mAP50": 0.85}, model_state_path=tmp_path)
        cb.finalize()  # ensures best/last symlinks are correct
    """

    def __init__(
        self,
        save_dir: str | Path,
        monitor: str = "val/mAP50",
        mode: str = "max",  # "max" | "min"
        save_period: int = 10,
        save_best: bool = True,
        save_last: bool = True,
    ) -> None:
        if mode not in ("max", "min"):
            raise ValueError(f"mode must be max|min, got {mode}")
        self.save_dir = Path(save_dir)
        self.save_dir.mkdir(parents=True, exist_ok=True)
        self.monitor = monitor
        self.mode = mode
        self.save_period = int(save_period)
        self.save_best = save_best
        self.save_last = save_last

        self.best_value: float | None = None
        self.best_epoch: int | None = None
        self.best_path: Path | None = None
        self.last_path: Path | None = None

    def _is_improved(self, value: float) -> bool:
        if self.best_value is None:
            return True
        if self.mode == "max":
            return value > self.best_value
        return value < self.best_value

    def on_epoch_end(
        self,
        epoch: int,
        metrics: dict,
        model_state_path: str | Path,
    ) -> None:
        """Called after each epoch with the latest weights file path."""
        model_state_path = Path(model_state_path)
        if not model_state_path.exists():
            return

        # Always update last
        if self.save_last:
            last = self.save_dir / "last.pt"
            shutil.copy2(model_state_path, last)
            self.last_path = last

        # Periodic
        if self.save_period > 0 and (epoch + 1) % self.save_period == 0:
            periodic = self.save_dir / f"epoch_{epoch + 1:03d}.pt"
            shutil.copy2(model_state_path, periodic)

        # Best
        if self.save_best and self.monitor in metrics:
            value = float(metrics[self.monitor])
            if self._is_improved(value):
                self.best_value = value
                self.best_epoch = epoch
                best = self.save_dir / "best.pt"
                shutil.copy2(model_state_path, best)
                self.best_path = best

    def finalize(self) -> dict:
        """Return summary of saved checkpoints."""
        return {
            "best_path": str(self.best_path) if self.best_path else None,
            "best_value": self.best_value,
            "best_epoch": self.best_epoch,
            "last_path": str(self.last_path) if self.last_path else None,
        }
