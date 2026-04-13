"""ReportGenerator — markdown report from a finished experiment's results."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from runner.io_utils import load_json


class ReportGenerator:
    """Walk results/<experiment_name>/*/metrics.json and produce a markdown report.

    Sections:
        1. Best combination
        2. Model comparison (grouped by metric_mode)
        3. Per-class AP table (best model)
        4. Parameter sensitivity (model fixed, params varied)
        5. Speed-accuracy tradeoff
        6. Failure cases (lowest per-class APs)
        7. Recommendations (heuristics)
        + Skipped models
    """

    def __init__(self, experiment_root: Path):
        self.experiment_root = Path(experiment_root)
        self.experiment_name = self.experiment_root.name
        self.results: list[dict] = self._load_results()

    def _load_results(self) -> list[dict]:
        out: list[dict] = []
        for metrics_path in sorted(self.experiment_root.glob("*/metrics.json")):
            try:
                out.append(load_json(metrics_path))
            except Exception:
                continue
        return out

    def write(self, output_path: Path) -> None:
        md = self.generate_markdown()
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(md)

    def generate_markdown(self) -> str:
        successful = [r for r in self.results if r.get("status") == "success"]
        skipped = [r for r in self.results if r.get("status") == "skipped"]
        failed = [r for r in self.results if r.get("status") == "failed"]

        parts: list[str] = []
        parts.append(f"# {self.experiment_name} — Grid Search Report\n")
        parts.append(f"> Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  \n")
        parts.append(
            f"> Total runs: **{len(self.results)}** "
            f"(success **{len(successful)}**, skipped **{len(skipped)}**, "
            f"failed **{len(failed)}**)\n"
        )
        parts.append("\n---\n\n")

        if not successful:
            parts.append("## No successful runs\n\nAll runs were skipped or failed. "
                         "Check the skipped_models section below.\n\n")
        else:
            parts.append(self._section_best_combo(successful))
            parts.append(self._section_model_comparison(successful))
            parts.append(self._section_per_class(successful))
            parts.append(self._section_parameter_sensitivity(successful))
            parts.append(self._section_speed_accuracy(successful))
            parts.append(self._section_failure_cases(successful))
            parts.append(self._section_recommendations(successful))

        if skipped or failed:
            parts.append(self._section_skipped(skipped, failed))

        return "".join(parts)

    # ------------------------------------------------------------------
    # Sections
    # ------------------------------------------------------------------

    def _section_best_combo(self, runs: list[dict]) -> str:
        sort_key = self._primary_metric_key(runs)
        sortable = [r for r in runs if _get_metric(r, sort_key) is not None]
        if not sortable:
            return "## Best combination\n\n_No comparable runs._\n\n"
        best = max(sortable, key=lambda r: _get_metric(r, sort_key) or 0.0)
        m = best.get("metrics", {})
        params = best.get("params", {})
        model = best.get("model", {})

        lines = ["## 1. Best Combination\n\n"]
        lines.append("| Field | Value |\n|---|---|\n")
        lines.append(f"| run_id | `{best.get('run_id')}` |\n")
        lines.append(f"| model | `{model.get('display') or model.get('name')}` |\n")
        if model.get("weights"):
            lines.append(f"| weights | `{model.get('weights')}` |\n")
        for k, v in params.items():
            lines.append(f"| {k} | `{v}` |\n")
        lines.append(f"| metric_mode | {m.get('metric_mode', '?')} |\n")
        for k in ("mAP_50", "mAP_50_95", "precision", "recall", "f1"):
            if m.get(k) is not None:
                lines.append(f"| {k} | **{m[k]:.4f}** |\n")
        if m.get("avg_inference_time_s") is not None:
            lines.append(f"| avg_inference_time | {m['avg_inference_time_s'] * 1000:.1f} ms/image |\n")
        lines.append("\n")
        return "".join(lines)

    def _section_model_comparison(self, runs: list[dict]) -> str:
        # Group by (model_display, metric_mode), then take the best per group
        by_group: dict[tuple, list[dict]] = defaultdict(list)
        for r in runs:
            disp = r["model"].get("display") or r["model"].get("name")
            mode = (r.get("metrics") or {}).get("metric_mode", "n/a")
            by_group[(disp, mode)].append(r)

        lines = ["## 2. Model Comparison\n\n"]
        lines.append("Best run per (model × metric_mode). Rows in different `metric_mode` "
                     "groups are NOT directly comparable.\n\n")
        lines.append("| Model | Metric Mode | Best mAP@50 | Avg mAP@50 | Best F1 | "
                     "Avg time (ms) | # runs |\n")
        lines.append("|---|---|---|---|---|---|---|\n")
        for (disp, mode), group in sorted(by_group.items(), key=lambda x: (-(_max_metric(x[1], 'mAP_50') or 0), x[0])):
            best_map = _max_metric(group, "mAP_50")
            avg_map = _avg_metric(group, "mAP_50")
            best_f1 = _max_metric(group, "f1")
            avg_time_s = _avg_metric(group, "avg_inference_time_s")
            avg_time_ms = avg_time_s * 1000 if avg_time_s is not None else None
            lines.append(
                f"| {disp} | {mode} "
                f"| {_fmt(best_map)} | {_fmt(avg_map)} | {_fmt(best_f1)} "
                f"| {_fmt(avg_time_ms, '.1f')} | {len(group)} |\n"
            )
        lines.append("\n")
        return "".join(lines)

    def _section_per_class(self, runs: list[dict]) -> str:
        sort_key = self._primary_metric_key(runs)
        sortable = [r for r in runs if _get_metric(r, sort_key) is not None]
        if not sortable:
            return ""
        best = max(sortable, key=lambda r: _get_metric(r, sort_key) or 0.0)
        per_class = (best.get("metrics") or {}).get("per_class_ap") or {}
        if not per_class:
            return ""

        lines = ["## 3. Per-Class AP (Best Model)\n\n"]
        lines.append(f"Model: `{best['model'].get('display') or best['model'].get('name')}`  \n")
        lines.append(f"Run: `{best.get('run_id')}`\n\n")
        lines.append("| Class ID | AP@50 |\n|---|---|\n")
        items = sorted(per_class.items(), key=lambda kv: -float(kv[1]))
        for cid, ap in items:
            lines.append(f"| {cid} | {float(ap):.4f} |\n")
        lines.append("\n")
        return "".join(lines)

    def _section_parameter_sensitivity(self, runs: list[dict]) -> str:
        # For each model, hold model fixed and show how the primary metric varies
        # with each grid axis (one table per (model, param)).
        lines = ["## 4. Parameter Sensitivity\n\n"]
        by_model: dict[str, list[dict]] = defaultdict(list)
        for r in runs:
            disp = r["model"].get("display") or r["model"].get("name")
            by_model[disp].append(r)

        for model_disp, group in by_model.items():
            if not group:
                continue
            param_axes: dict[str, set] = defaultdict(set)
            for r in group:
                for k, v in (r.get("params") or {}).items():
                    if isinstance(v, (int, float, str, bool)):
                        param_axes[k].add(v)

            interesting = {k: sorted(vs) for k, vs in param_axes.items() if len(vs) > 1}
            if not interesting:
                continue
            lines.append(f"### {model_disp}\n\n")
            for axis, values in interesting.items():
                lines.append(f"**{axis}** sensitivity:\n\n")
                lines.append("| value | best mAP@50 | best F1 | avg time (ms) |\n")
                lines.append("|---|---|---|---|\n")
                for v in values:
                    sub = [r for r in group if (r.get("params") or {}).get(axis) == v]
                    best_map = _max_metric(sub, "mAP_50")
                    best_f1 = _max_metric(sub, "f1")
                    avg_time_s = _avg_metric(sub, "avg_inference_time_s")
                    avg_time_ms = avg_time_s * 1000 if avg_time_s is not None else None
                    lines.append(f"| {v} | {_fmt(best_map)} | {_fmt(best_f1)} | {_fmt(avg_time_ms, '.1f')} |\n")
                lines.append("\n")
        return "".join(lines)

    def _section_speed_accuracy(self, runs: list[dict]) -> str:
        lines = ["## 5. Speed–Accuracy Tradeoff\n\n"]
        lines.append("All successful runs (sorted by mAP@50 desc):\n\n")
        lines.append("| run_id | model | mAP@50 | F1 | avg time (ms) |\n")
        lines.append("|---|---|---|---|---|\n")
        sortable = [r for r in runs if _get_metric(r, "mAP_50") is not None]
        sortable.sort(key=lambda r: -(_get_metric(r, "mAP_50") or 0))
        for r in sortable[:20]:
            disp = r["model"].get("display") or r["model"].get("name")
            map50 = _get_metric(r, "mAP_50")
            f1 = _get_metric(r, "f1")
            t_s = _get_metric(r, "avg_inference_time_s")
            t_ms = t_s * 1000 if t_s is not None else None
            lines.append(
                f"| {r.get('run_id')} | {disp} | {_fmt(map50)} | {_fmt(f1)} | {_fmt(t_ms, '.1f')} |\n"
            )
        lines.append("\n")
        return "".join(lines)

    def _section_failure_cases(self, runs: list[dict]) -> str:
        sort_key = self._primary_metric_key(runs)
        sortable = [r for r in runs if _get_metric(r, sort_key) is not None]
        if not sortable:
            return ""
        best = max(sortable, key=lambda r: _get_metric(r, sort_key) or 0.0)
        per_class = (best.get("metrics") or {}).get("per_class_ap") or {}
        if not per_class:
            return ""

        lines = ["## 6. Weakest Classes (Best Model)\n\n"]
        lines.append("Bottom 5 classes by AP@50 — candidates for targeted improvement.\n\n")
        items = sorted(per_class.items(), key=lambda kv: float(kv[1]))[:5]
        lines.append("| Class ID | AP@50 |\n|---|---|\n")
        for cid, ap in items:
            lines.append(f"| {cid} | {float(ap):.4f} |\n")
        lines.append("\n")
        return "".join(lines)

    def _section_recommendations(self, runs: list[dict]) -> str:
        lines = ["## 7. Recommendations\n\n"]
        sort_key = self._primary_metric_key(runs)
        sortable = [r for r in runs if _get_metric(r, sort_key) is not None]
        if not sortable:
            return "".join(lines) + "_No data._\n\n"

        best = max(sortable, key=lambda r: _get_metric(r, sort_key) or 0.0)
        best_disp = best["model"].get("display") or best["model"].get("name")
        best_metric = _get_metric(best, sort_key) or 0.0
        lines.append(f"1. **Primary**: `{best_disp}` ({sort_key}={best_metric:.4f}).\n")

        # Fastest with reasonable accuracy
        candidates = [r for r in sortable if (_get_metric(r, sort_key) or 0) >= best_metric * 0.85]
        if candidates:
            fastest = min(candidates, key=lambda r: _get_metric(r, "avg_inference_time_s") or 1e18)
            f_disp = fastest["model"].get("display") or fastest["model"].get("name")
            f_t_s = _get_metric(fastest, "avg_inference_time_s")
            f_metric = _get_metric(fastest, sort_key) or 0.0
            if fastest is not best:
                lines.append(
                    f"2. **Fastest within 15% of best**: `{f_disp}` "
                    f"({sort_key}={f_metric:.4f}, time={(f_t_s or 0) * 1000:.1f} ms/image).\n"
                )

        # Find worst (data point for retraining decisions)
        worst = min(sortable, key=lambda r: _get_metric(r, sort_key) or 0.0)
        if worst is not best:
            w_disp = worst["model"].get("display") or worst["model"].get("name")
            w_metric = _get_metric(worst, sort_key) or 0.0
            lines.append(
                f"3. **Avoid**: `{w_disp}` ({sort_key}={w_metric:.4f}) — "
                f"weakest configuration in this grid.\n"
            )
        lines.append("\n")
        return "".join(lines)

    def _section_skipped(self, skipped: list[dict], failed: list[dict]) -> str:
        lines = ["## Skipped & Failed Models\n\n"]
        if skipped:
            lines.append("### Skipped (not installed)\n\n")
            seen: set[str] = set()
            for r in skipped:
                disp = r["model"].get("display") or r["model"].get("name")
                err = (r.get("error") or "").split(".")[0]
                key = f"{disp}|{err}"
                if key in seen:
                    continue
                seen.add(key)
                lines.append(f"- `{disp}` — {err}\n")
            lines.append("\n")
        if failed:
            lines.append("### Failed\n\n")
            for r in failed[:10]:
                disp = r["model"].get("display") or r["model"].get("name")
                err = (r.get("error") or "")[:200]
                lines.append(f"- `{r.get('run_id')}` (`{disp}`) — {err}\n")
            lines.append("\n")
        return "".join(lines)

    # ------------------------------------------------------------------

    def _primary_metric_key(self, runs: list[dict]) -> str:
        if not runs:
            return "mAP_50"
        first_metrics = (runs[0].get("metrics") or {})
        for k in ("mAP_50", "top1_accuracy", "num_edges_mean", "num_lines_mean", "num_texts_mean"):
            if k in first_metrics and first_metrics[k] is not None:
                return k
        return "mAP_50"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_metric(run: dict, key: str) -> float | None:
    v = (run.get("metrics") or {}).get(key)
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _max_metric(runs: list[dict], key: str) -> float | None:
    vals = [_get_metric(r, key) for r in runs]
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def _avg_metric(runs: list[dict], key: str) -> float | None:
    vals = [_get_metric(r, key) for r in runs]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _fmt(v: Any, spec: str = ".4f") -> str:
    if v is None:
        return "—"
    try:
        return format(float(v), spec)
    except (TypeError, ValueError):
        return str(v)
