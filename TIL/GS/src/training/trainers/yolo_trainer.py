"""YOLOv8 fine-tuning trainer.

Wraps ``ultralytics.YOLO.train()`` with config-driven hyperparameters and
deterministic output paths. Replaces the ad-hoc ``mockup/finetune.py``
script with a structured ``BaseTrainer`` subclass that:

  - Reads everything from a YAML config (no CLI args)
  - Writes outputs to ``training/runs/<exp_name>/`` (not ``mockup/runs/``)
  - Returns a ``TrainResult`` with best/last paths + metrics dict
  - Saves a ``dataset_snapshot.json`` for reproducibility
  - Uses ``model.train(project=, name=)`` to keep ultralytics from
    creating its own ``runs/train/exp*`` siblings
"""
from __future__ import annotations

import _bootstrap  # noqa: F401  # sys.path setup

from pathlib import Path
from typing import Any

from trainers.base import BaseTrainer, NotInstalledError, DataNotFoundError

TRAINING_ROOT = Path(__file__).resolve().parents[1]
RUNS_ROOT = TRAINING_ROOT / "runs"


class YOLOv8Trainer(BaseTrainer):
    """YOLOv8 fine-tuning via the ultralytics SDK.

    Config schema (see ``configs/finetune/m4_yolov8n.yaml``):
        experiment:
          name: str
          module_type: m4_detection
        model:
          name: yolov8 | yolov8n | ...
          base_weights: yolov8n.pt | path/to/best.pt
          architecture: yolov8n   # informational
        dataset:
          config: configs/data/digitize_pid_v1.yaml
        training:
          epochs: int
          batch_size: int
          image_size: int
          optimizer: AdamW | SGD | auto
          lr0: float
          lrf: float
          warmup_epochs: int
          weight_decay: float
          freeze_backbone: int       # epochs to freeze (None to skip)
          early_stopping:
            patience: int
          checkpoint:
            save_period: int
        device: cuda | cpu | 0
        seed: int
    """

    name = "yolov8"
    install_hint = (
        "ultralytics not installed. Install with: pip install ultralytics"
    )

    def __init__(self) -> None:
        super().__init__()
        self.model: Any = None
        self.data_yaml_path: str = ""
        self._results: Any = None  # ultralytics Results object

    # -- introspection -------------------------------------------------------

    def is_available(self) -> bool:
        try:
            import ultralytics  # noqa: F401
            return True
        except ImportError:
            return False

    # -- lifecycle -----------------------------------------------------------

    def setup(self, config: dict) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise NotInstalledError(self.install_hint) from e

        self.config = config

        # Resolve dataset
        ds_cfg_path = config.get("dataset", {}).get("config")
        if not ds_cfg_path:
            raise ValueError("config.dataset.config (path to data yaml) is required")
        ds_cfg_abs = (TRAINING_ROOT / ds_cfg_path).resolve()
        if not ds_cfg_abs.exists():
            raise DataNotFoundError(f"dataset config not found: {ds_cfg_abs}")

        from runner.io_utils import load_yaml  # type: ignore  # via experiments/
        ds_cfg = load_yaml(ds_cfg_abs)

        # data.yaml — prefer the source-provided one, otherwise build one
        src = ds_cfg.get("source", {})
        ds_yaml_rel = src.get("data_yaml")
        if ds_yaml_rel:
            data_yaml = (TRAINING_ROOT / ds_yaml_rel).resolve()
            if not data_yaml.exists():
                raise DataNotFoundError(f"data.yaml not found: {data_yaml}")
            self.data_yaml_path = str(data_yaml)
        else:
            raise DataNotFoundError(
                "dataset.source.data_yaml is required for YOLO training "
                "(or generate one with FormatConverter)"
            )

        # Load base weights
        model_cfg = config.get("model", {})
        base_weights = model_cfg.get("base_weights") or "yolov8n.pt"
        # Resolve relative to mockup/ for legacy weights
        bw_path = Path(base_weights)
        if not bw_path.is_absolute():
            candidates = [
                TRAINING_ROOT / base_weights,
                TRAINING_ROOT.parent / "mockup" / base_weights,
            ]
            for c in candidates:
                if c.exists():
                    bw_path = c
                    break
        # ultralytics will auto-download if it's a known model name like "yolov8n.pt"
        self.model = YOLO(str(bw_path))

        # Compute checkpoint dir up front so dry-run can show it
        exp_name = config.get("experiment", {}).get("name", "yolov8_run")
        self.checkpoint_dir = RUNS_ROOT / exp_name

    def train(self) -> dict:
        from ultralytics import YOLO  # noqa: F401  # already imported in setup

        tc = self.config.get("training", {})
        device = self.config.get("device", "cuda")

        # ultralytics writes to <project>/<name>/. We make project=runs/, name=<exp>
        # so the absolute output is runs/<exp>/{weights/best.pt, results.csv, ...}
        project = str(RUNS_ROOT.resolve())
        name = self.config.get("experiment", {}).get("name", "yolov8_run")

        kwargs = dict(
            data=self.data_yaml_path,
            epochs=int(tc.get("epochs", 50)),
            batch=int(tc.get("batch_size", 8)),
            imgsz=int(tc.get("image_size", 640)),
            device=device,
            project=project,
            name=name,
            exist_ok=True,
            patience=int(tc.get("early_stopping", {}).get("patience", 20)),
            save=True,
            save_period=int(tc.get("checkpoint", {}).get("save_period", 10)),
            cache=False,
            workers=int(tc.get("workers", 4)),
            pretrained=True,
            optimizer=tc.get("optimizer", "auto"),
            lr0=float(tc.get("lr0", 0.01)),
            lrf=float(tc.get("lrf", 0.01)),
            warmup_epochs=float(tc.get("warmup_epochs", 3)),
            weight_decay=float(tc.get("weight_decay", 0.0005)),
            seed=int(self.config.get("seed", 42)),
            verbose=True,
            plots=True,
        )

        # Optional freeze
        freeze = tc.get("freeze_backbone")
        if freeze is not None:
            kwargs["freeze"] = int(freeze)

        try:
            self._results = self.model.train(**kwargs)
        except RuntimeError as e:
            # CUDA OOM — fail-fast with a clear message
            msg = str(e).lower()
            if "out of memory" in msg or "cuda" in msg:
                raise RuntimeError(
                    f"CUDA out of memory during training. "
                    f"Reduce batch_size (currently {kwargs['batch']}) "
                    f"or image_size (currently {kwargs['imgsz']}). "
                    f"Original error: {e}"
                ) from e
            raise

        # Locate output paths
        save_dir = Path(self._results.save_dir) if hasattr(self._results, "save_dir") else (RUNS_ROOT / name)
        weights_dir = save_dir / "weights"
        best_pt = weights_dir / "best.pt"
        last_pt = weights_dir / "last.pt"

        # Snapshot the dataset for reproducibility
        try:
            from data_pipeline.version_manager import DatasetVersionManager
            from runner.io_utils import load_yaml  # type: ignore
            ds_cfg_path = self.config.get("dataset", {}).get("config")
            ds_cfg = load_yaml((TRAINING_ROOT / ds_cfg_path).resolve())
            src = ds_cfg.get("source", {})
            split = ds_cfg.get("split", {})
            train_sub = split.get("train_subdir", "train")
            images_dir = (TRAINING_ROOT / src.get("images_dir", "")).resolve() / train_sub
            labels_dir = (TRAINING_ROOT / src.get("labels_dir", "")).resolve() / train_sub
            snap = DatasetVersionManager.snapshot(
                name=ds_cfg.get("dataset", {}).get("name", "unknown"),
                version=str(ds_cfg.get("dataset", {}).get("version", "1.0.0")),
                images_dir=images_dir,
                labels_dir=labels_dir,
            )
            snap.save(save_dir / "dataset_snapshot.json")
        except Exception as e:
            # Non-fatal — print and continue
            print(f"[YOLOv8Trainer] dataset snapshot failed: {e}")

        # Pull final epoch metrics if available
        train_metrics: dict = {}
        if hasattr(self._results, "results_dict"):
            try:
                train_metrics = {
                    k: float(v) for k, v in self._results.results_dict.items()
                    if isinstance(v, (int, float))
                }
            except Exception:
                pass

        return {
            "best_weights": str(best_pt) if best_pt.exists() else None,
            "last_weights": str(last_pt) if last_pt.exists() else None,
            "train_metrics": train_metrics,
            "extras": {
                "save_dir": str(save_dir),
                "ultralytics_results_dict": train_metrics,
            },
        }

    def evaluate(self, weights: str) -> dict:
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise NotInstalledError(self.install_hint) from e

        model = YOLO(weights)
        try:
            metrics = model.val(
                data=self.data_yaml_path,
                split="val",
                device=self.config.get("device", "cuda"),
                verbose=False,
            )
        except Exception as e:
            return {"_eval_error": str(e)}

        # Flatten what we care about
        out: dict = {}
        try:
            box = metrics.box
            out["mAP_50"] = float(box.map50)
            out["mAP_50_95"] = float(box.map)
            out["precision"] = float(box.mp)
            out["recall"] = float(box.mr)
        except AttributeError:
            pass
        return out

    def export(self, weights: str, format: str = "onnx") -> str | None:
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise NotInstalledError(self.install_hint) from e
        try:
            model = YOLO(weights)
            exported = model.export(format=format)
            return str(exported) if exported else None
        except Exception as e:
            print(f"[YOLOv8Trainer.export] failed: {e}")
            return None
