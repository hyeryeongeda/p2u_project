"""GridSearchRunner — cartesian combination generation + sequential execution."""
from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import experiments._bootstrap  # noqa: F401

from runner.evaluator import load_eval_metadata
from runner.io_utils import (
    combo_run_id,
    ensure_dir,
    load_yaml,
    now_iso,
    save_yaml,
)
from runner.leaderboard import regenerate_leaderboard
from runner.single_run import SingleRun
from runner.tracker import ExperimentTracker


class GridSearchRunner:
    """Drives a grid search defined by a YAML config.

    The grid YAML schema:
        experiment:
          name: <str>             # used as the results subdir name
          module_type: <m4_detection|m5_line|m6_ocr|m7_topology>
          eval_dataset: <path>    # data dir containing metadata.json
          repeat: <int>           # default 1
        grid:
          model:
            - name: <str>         # registry key
              display: <str>      # optional human label
              weights: <path>     # optional
              <other model-specific kwargs>
          <param>: [v1, v2, v3]   # any number of top-level grid axes

    Cartesian product is computed PER MODEL TRACK so model-specific kwargs are
    preserved as a unit.
    """

    def __init__(
        self,
        grid_config_path: Path,
        output_root: Path,
        device: str = "cuda",
    ):
        self.config_path = Path(grid_config_path)
        self.config = load_yaml(self.config_path)
        self.output_root = Path(output_root)
        self.device = device

        exp = self.config.get("experiment", {})
        self.experiment_name: str = exp.get("name", self.config_path.stem)
        self.module_type: str = exp.get("module_type", "m4_detection")
        self.eval_dataset_path: str = exp.get("eval_dataset", "data/eval_set")
        self.repeat: int = int(exp.get("repeat", 1))
        self.experiment_root = ensure_dir(self.output_root / self.experiment_name)

    def generate_combinations(
        self,
        only_models: list[str] | None = None,
        exclude_models: list[str] | None = None,
    ) -> list[dict]:
        """Build the cartesian product of model × top-level grid axes.

        only_models / exclude_models filter the model list by matching either
        ``model.display`` or ``model.name`` (case-insensitive). Filters are
        applied before the cartesian product, so ``--only-models model_c``
        runs only model_c's parameter sweep instead of everything.
        """
        grid = dict(self.config.get("grid", {}))
        models = grid.pop("model", [])
        if not models:
            raise ValueError(f"grid.model is empty in {self.config_path}")

        models = self._filter_models(models, only_models, exclude_models)
        if not models:
            raise ValueError(
                f"No models remaining after filter "
                f"(only={only_models}, exclude={exclude_models})"
            )

        param_keys = list(grid.keys())
        param_values: list[list] = []
        for k in param_keys:
            v = grid[k]
            param_values.append(v if isinstance(v, list) else [v])

        combos: list[dict] = []
        for model_dict in models:
            for vals in itertools.product(*param_values):
                combo: dict = {"model": dict(model_dict)}
                for k, v in zip(param_keys, vals):
                    combo[k] = v
                combos.append(combo)
        return combos

    @staticmethod
    def _filter_models(
        models: list[dict],
        only_models: list[str] | None,
        exclude_models: list[str] | None,
    ) -> list[dict]:
        def _keys(m: dict) -> set[str]:
            return {
                str(m.get("display", "")).lower(),
                str(m.get("name", "")).lower(),
            }

        filtered = list(models)
        if only_models:
            wanted = {s.lower() for s in only_models}
            filtered = [m for m in filtered if _keys(m) & wanted]
        if exclude_models:
            blocked = {s.lower() for s in exclude_models}
            filtered = [m for m in filtered if not (_keys(m) & blocked)]
        return filtered

    def run(
        self,
        limit: int | None = None,
        eval_dataset_override: str | None = None,
        only_models: list[str] | None = None,
        exclude_models: list[str] | None = None,
        skip_existing: bool = False,
    ) -> Path:
        combos = self.generate_combinations(
            only_models=only_models,
            exclude_models=exclude_models,
        )
        if limit:
            combos = combos[:limit]
        total = len(combos) * self.repeat

        eval_path = eval_dataset_override or self.eval_dataset_path
        # eval_dataset path may be relative to the grid config or to experiments root
        eval_resolved = self._resolve_path(eval_path)
        eval_meta = load_eval_metadata(eval_resolved)

        tracker = ExperimentTracker(
            experiment_name=self.experiment_name,
            output_root=self.output_root,
            backend="local",
        )

        # Snapshot the grid config into the experiment dir for traceability
        save_yaml(
            self.experiment_root / "grid_config_snapshot.yaml",
            {**self.config, "_started_at": now_iso(), "_resolved_eval": str(eval_resolved)},
        )

        print(f"[GridSearch] {self.experiment_name}")
        if only_models or exclude_models:
            print(f"[GridSearch] filter: only={only_models or []}  "
                  f"exclude={exclude_models or []}")
        print(f"[GridSearch] {len(combos)} combinations × {self.repeat} repeat = {total} runs")
        print(f"[GridSearch] eval_dataset: {eval_resolved}")
        print(f"[GridSearch] output_root:  {self.experiment_root}")

        for i, combo in enumerate(combos):
            for r in range(self.repeat):
                run_id = combo_run_id(combo, repeat=r if self.repeat > 1 else None)
                model_disp = combo["model"].get("display") or combo["model"].get("name")
                params = {k: v for k, v in combo.items() if k != "model"}
                params_str = ", ".join(f"{k}={v}" for k, v in params.items())

                if skip_existing and (self.experiment_root / run_id / "metrics.json").exists():
                    print(f"\n--- [{run_id}]  {model_disp}  |  {params_str}  [SKIP: already exists]")
                    continue

                print(f"\n--- [{run_id}]  {model_disp}  |  {params_str}")

                tracker.start_run(run_id, {"model": combo["model"], "params": params})

                runner = SingleRun(
                    run_id=run_id,
                    module_type=self.module_type,
                    model_config=combo["model"],
                    params=params,
                    eval_dataset_metadata=eval_meta,
                    output_root=self.experiment_root,
                    device=self.device,
                )
                result = runner.execute()
                tracker.log_metrics(run_id, result.get("metrics", {}))
                tracker.end_run(run_id, status=result["status"], error=result.get("error"))

                status = result["status"]
                if status == "success":
                    m = result["metrics"]
                    if "mAP_50" in m and m["mAP_50"] is not None:
                        print(f"  → mAP_50={m.get('mAP_50', 0):.4f}  "
                              f"avg_time={m.get('avg_inference_time_s', 0):.3f}s")
                    elif "num_lines_mean" in m:
                        print(f"  → num_lines_mean={m.get('num_lines_mean', 0):.1f}")
                    elif "num_texts_mean" in m:
                        print(f"  → num_texts_mean={m.get('num_texts_mean', 0):.1f}")
                else:
                    print(f"  → {status}: {result.get('error', '')[:100]}")

        tracker.finalize()
        sort_key = "mAP_50" if self.module_type == "m4_detection" else self._default_sort_key()
        leaderboard_path = regenerate_leaderboard(
            self.experiment_root, sort_key=sort_key, descending=True
        )

        # Auto-generate the markdown report so the GUI / Leaderboards tab
        # always has fresh content without the user clicking 'regenerate'.
        try:
            from runner.report_generator import ReportGenerator
            gen = ReportGenerator(self.experiment_root)
            report_path = self.experiment_root / "reports" / "report.md"
            gen.write(report_path)
            print(f"[GridSearch] {self.experiment_name} done. "
                  f"Leaderboard: {leaderboard_path}, Report: {report_path}")
        except Exception as e:
            print(f"[GridSearch] {self.experiment_name} done. Leaderboard: {leaderboard_path}")
            print(f"[GridSearch] WARNING: report generation failed: {e}")

        return leaderboard_path

    def _default_sort_key(self) -> str:
        return {
            "m4_detection": "mAP_50",
            "m5_line": "num_lines_mean",
            "m6_ocr": "num_texts_mean",
            "m7_topology": "num_edges_mean",
            "m10_vlm": "top1_accuracy",
        }.get(self.module_type, "mAP_50")

    def _resolve_path(self, p: str) -> Path:
        candidate = Path(p)
        if candidate.is_absolute() and candidate.exists():
            return candidate
        # Try relative to experiments/ root (most common)
        from experiments._bootstrap import EXPERIMENTS_ROOT
        rel_to_exp = (EXPERIMENTS_ROOT / p).resolve()
        if rel_to_exp.exists():
            return rel_to_exp
        # Try relative to grid config dir
        rel_to_cfg = (self.config_path.parent / p).resolve()
        if rel_to_cfg.exists():
            return rel_to_cfg
        return rel_to_exp  # Will fail loudly downstream with clear error
