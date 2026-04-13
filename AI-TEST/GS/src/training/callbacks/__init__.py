"""Training callbacks — checkpoint, early stopping, metric logging.

These are framework-agnostic helpers for trainers that don't have built-in
equivalents (most do — ultralytics handles checkpointing and early stopping
itself, transformers.Trainer too). For custom trainers (Relationformer)
these are wired into the training loop manually.
"""
from __future__ import annotations

from callbacks.checkpoint import CheckpointCallback  # noqa: F401
from callbacks.early_stopping import EarlyStoppingCallback  # noqa: F401
from callbacks.metric_logger import MetricLogger  # noqa: F401
