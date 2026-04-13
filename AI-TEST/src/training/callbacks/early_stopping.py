"""Early stopping callback — patience-based monitor."""
from __future__ import annotations


class EarlyStoppingCallback:
    """Stop training when a monitored metric stops improving.

    Usage:
        es = EarlyStoppingCallback(monitor="val/mAP50", mode="max", patience=20)
        for epoch in range(epochs):
            ...
            if es.on_epoch_end(epoch, {"val/mAP50": 0.85}):
                print(f"Early stopped at epoch {epoch}, best epoch={es.best_epoch}")
                break
    """

    def __init__(
        self,
        monitor: str = "val/mAP50",
        mode: str = "max",
        patience: int = 20,
        min_delta: float = 0.0,
    ) -> None:
        if mode not in ("max", "min"):
            raise ValueError(f"mode must be max|min, got {mode}")
        self.monitor = monitor
        self.mode = mode
        self.patience = int(patience)
        self.min_delta = float(min_delta)

        self.best_value: float | None = None
        self.best_epoch: int | None = None
        self.bad_epochs: int = 0
        self.stopped: bool = False

    def _improved(self, value: float) -> bool:
        if self.best_value is None:
            return True
        if self.mode == "max":
            return value > self.best_value + self.min_delta
        return value < self.best_value - self.min_delta

    def on_epoch_end(self, epoch: int, metrics: dict) -> bool:
        """Return True if training should stop."""
        if self.monitor not in metrics:
            return False
        value = float(metrics[self.monitor])
        if self._improved(value):
            self.best_value = value
            self.best_epoch = epoch
            self.bad_epochs = 0
        else:
            self.bad_epochs += 1
        if self.bad_epochs >= self.patience:
            self.stopped = True
            return True
        return False
