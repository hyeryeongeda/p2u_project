"""ExperimentTracker — local JSON backend by default, optional MLflow."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from runner.io_utils import ensure_dir, load_json, save_json


class ExperimentTracker:
    """Lightweight tracker. Always writes local JSON; optionally also MLflow.

    Backend 'mlflow' is opt-in and silently no-ops if mlflow is not installed.
    """

    def __init__(
        self,
        experiment_name: str,
        output_root: Path,
        backend: str = "local",
    ):
        self.experiment_name = experiment_name
        self.output_root = ensure_dir(Path(output_root) / experiment_name)
        self.backend = backend
        self._mlflow_active = False
        if backend == "mlflow":
            self._init_mlflow()
        self._index_path = self.output_root / "index.json"
        self._index: dict = {"experiment": experiment_name, "runs": {}}
        if self._index_path.exists():
            try:
                self._index = load_json(self._index_path)
            except Exception:
                pass

    def _init_mlflow(self) -> None:
        try:
            import mlflow  # type: ignore
        except ImportError:
            self._mlflow_active = False
            return
        try:
            mlflow.set_experiment(self.experiment_name)
            self._mlflow_active = True
        except Exception:
            self._mlflow_active = False

    def start_run(self, run_id: str, config: dict) -> None:
        self._index["runs"][run_id] = {
            "config": config,
            "status": "running",
            "metrics": None,
        }
        self._save_index()
        if self._mlflow_active:
            try:
                import mlflow  # type: ignore
                mlflow.start_run(run_name=run_id)
                mlflow.log_params(_flatten(config))
            except Exception:
                pass

    def log_metrics(self, run_id: str, metrics: dict) -> None:
        if run_id in self._index["runs"]:
            self._index["runs"][run_id]["metrics"] = metrics
        self._save_index()
        if self._mlflow_active:
            try:
                import mlflow  # type: ignore
                numeric = {k: float(v) for k, v in metrics.items()
                           if isinstance(v, (int, float))}
                mlflow.log_metrics(numeric)
            except Exception:
                pass

    def end_run(self, run_id: str, status: str, error: str | None = None) -> None:
        if run_id in self._index["runs"]:
            self._index["runs"][run_id]["status"] = status
            self._index["runs"][run_id]["error"] = error
        self._save_index()
        if self._mlflow_active:
            try:
                import mlflow  # type: ignore
                mlflow.end_run(status="FINISHED" if status == "success" else "FAILED")
            except Exception:
                pass

    def finalize(self) -> None:
        self._save_index()

    def _save_index(self) -> None:
        save_json(self._index_path, self._index)


def _flatten(d: dict, prefix: str = "") -> dict:
    out: dict = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, key))
        elif isinstance(v, (str, int, float, bool)) or v is None:
            out[key] = v
        else:
            out[key] = str(v)
    return out
