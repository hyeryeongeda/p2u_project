"""Abstract base class and shared dataclasses for all trainers.

Every concrete trainer (YOLOv8Trainer, TrOCRTrainer, QwenVLLoRATrainer,
RelationformerTrainer) extends ``BaseTrainer`` and implements the four
abstract methods. The factory in ``trainers/__init__.py`` maps registry
names to trainer classes.

Pattern matches the experiment registry's ``BaseDetector`` etc. so that the
mental model is consistent across the two infrastructures.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class NotInstalledError(RuntimeError):
    """Raised when a trainer's optional dependency is missing.

    The CLI catches this and exits 1 with a clean message — no traceback.
    Examples:
      - peft missing for VLM LoRA
      - albumentations missing for advanced augmentation
      - HuggingFace transformers cache miss with no network
    """


class DataNotFoundError(RuntimeError):
    """Raised when a trainer is invoked without the required training data.

    Examples:
      - Relationformer needs GT graph annotations in PID2Graph format
      - VLM-LoRA needs symbol crops extracted from YOLO labels
    """


# ---------------------------------------------------------------------------
# Result envelope
# ---------------------------------------------------------------------------


@dataclass
class TrainResult:
    """Standardised result returned by every BaseTrainer.run() invocation.

    The CLI / report generator / registry bridge consume this directly.
    Trainer-specific extra fields go in ``extras`` (e.g. ultralytics
    ``results_dict``).
    """

    # Required
    trainer_name: str
    experiment_name: str
    config_snapshot: dict
    elapsed_s: float
    status: str  # "success" | "failed" | "skipped"

    # Output artifacts
    best_weights: str | None = None       # absolute path to best.pt / adapter dir
    last_weights: str | None = None
    checkpoint_dir: str | None = None     # parent directory holding all artefacts

    # Training metrics
    train_metrics: dict = field(default_factory=dict)   # final-epoch loss/mAP/etc.
    eval_metrics: dict = field(default_factory=dict)    # held-out test set metrics

    # Diagnostics
    error: str | None = None              # populated when status="failed"
    skipped_reason: str | None = None     # populated when status="skipped"

    # Trainer-specific extras
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "trainer_name": self.trainer_name,
            "experiment_name": self.experiment_name,
            "status": self.status,
            "elapsed_s": self.elapsed_s,
            "best_weights": self.best_weights,
            "last_weights": self.last_weights,
            "checkpoint_dir": self.checkpoint_dir,
            "train_metrics": self.train_metrics,
            "eval_metrics": self.eval_metrics,
            "error": self.error,
            "skipped_reason": self.skipped_reason,
            "extras": self.extras,
        }


# ---------------------------------------------------------------------------
# Base trainer
# ---------------------------------------------------------------------------


class BaseTrainer(ABC):
    """Abstract interface every trainer must implement.

    Lifecycle:
      ``run(config)`` → ``setup(config)`` → ``train()`` → ``evaluate(...)`` → return TrainResult

    Subclasses should override the four abstract methods. ``run()`` provides
    a default orchestration that handles timing, error capture, and result
    packaging — most trainers should NOT override it unless they need a
    different lifecycle.
    """

    name: ClassVar[str] = "base"
    install_hint: ClassVar[str] = ""

    def __init__(self) -> None:
        self.config: dict = {}
        self.experiment_name: str = ""
        self.checkpoint_dir: Path | None = None

    # -- introspection -------------------------------------------------------

    def is_available(self) -> bool:
        """Return True if all required dependencies are importable.

        Subclasses with optional deps (peft, albumentations) override this
        to perform a lightweight import check WITHOUT actually loading the
        model. The CLI uses this for the ``list`` command.
        """
        return True

    # -- lifecycle (subclasses implement) ------------------------------------

    @abstractmethod
    def setup(self, config: dict) -> None:
        """Load model, prepare dataset, validate config.

        Should be cheap enough that ``--dry-run`` can call it without
        committing to a full training run. Heavy weight downloads happen here
        only if absolutely necessary; prefer to defer to ``train()``.
        """
        ...

    @abstractmethod
    def train(self) -> dict:
        """Run the training loop.

        Returns a dict with at least ``best_weights`` and ``train_metrics``
        keys. The default ``run()`` orchestration packs this into a
        ``TrainResult``.
        """
        ...

    @abstractmethod
    def evaluate(self, weights: str) -> dict:
        """Evaluate the trained weights on the held-out test/val set.

        Returns a flat dict of metrics (mAP50, accuracy, CER, etc.).
        Trainers that share the val set with training (e.g. YOLO uses
        val automatically during training) can return the val metrics
        as-is without re-running.
        """
        ...

    @abstractmethod
    def export(self, weights: str, format: str = "onnx") -> str | None:
        """Export trained weights to a deployment format.

        Returns the exported file path, or None if export not supported.
        Most trainers can leave this as a no-op for the first round.
        """
        ...

    # -- orchestration (default implementation) ------------------------------

    def run(self, config: dict, dry_run: bool = False) -> TrainResult:
        """Full lifecycle: setup → train → evaluate → return TrainResult.

        Catches NotInstalledError and DataNotFoundError → status="skipped".
        Catches all other exceptions → status="failed" with traceback in error.
        """
        import time
        import traceback

        self.config = config
        self.experiment_name = config.get("experiment", {}).get("name", self.name)

        t0 = time.perf_counter()

        try:
            self.setup(config)
        except (NotInstalledError, DataNotFoundError) as e:
            return TrainResult(
                trainer_name=self.name,
                experiment_name=self.experiment_name,
                config_snapshot=config,
                elapsed_s=time.perf_counter() - t0,
                status="skipped",
                skipped_reason=str(e),
            )
        except Exception as e:
            return TrainResult(
                trainer_name=self.name,
                experiment_name=self.experiment_name,
                config_snapshot=config,
                elapsed_s=time.perf_counter() - t0,
                status="failed",
                error=f"setup() raised {type(e).__name__}: {e}\n{traceback.format_exc()}",
            )

        if dry_run:
            return TrainResult(
                trainer_name=self.name,
                experiment_name=self.experiment_name,
                config_snapshot=config,
                elapsed_s=time.perf_counter() - t0,
                status="success",
                extras={"dry_run": True},
            )

        try:
            train_out = self.train()
        except (NotInstalledError, DataNotFoundError) as e:
            return TrainResult(
                trainer_name=self.name,
                experiment_name=self.experiment_name,
                config_snapshot=config,
                elapsed_s=time.perf_counter() - t0,
                status="skipped",
                skipped_reason=str(e),
            )
        except Exception as e:
            return TrainResult(
                trainer_name=self.name,
                experiment_name=self.experiment_name,
                config_snapshot=config,
                elapsed_s=time.perf_counter() - t0,
                status="failed",
                error=f"train() raised {type(e).__name__}: {e}\n{traceback.format_exc()}",
            )

        best = train_out.get("best_weights")
        eval_out: dict = {}
        if best:
            try:
                eval_out = self.evaluate(best)
            except Exception as e:
                # Eval failure shouldn't lose the trained weights
                eval_out = {"_eval_error": str(e)}

        return TrainResult(
            trainer_name=self.name,
            experiment_name=self.experiment_name,
            config_snapshot=config,
            elapsed_s=time.perf_counter() - t0,
            status="success",
            best_weights=best,
            last_weights=train_out.get("last_weights"),
            checkpoint_dir=str(self.checkpoint_dir) if self.checkpoint_dir else None,
            train_metrics=train_out.get("train_metrics", {}),
            eval_metrics=eval_out,
            extras=train_out.get("extras", {}),
        )
